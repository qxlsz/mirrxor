# Temporal network audit against Pulse v0.4

Independent evaluator for a future temporal network, compared with the two
frozen Pulse v0.4 candidates on **prior data replay only**. Standard library
only (tested with Python 3.9.6). Nothing here imports `pulse/`, runs a
model, reads recordings, uses the network or costs anything. No candidate
has been scored. Tests use invented windows and the tracked public counts.

**Research only.** A pass says a frozen candidate was no worse than v0.4 on
these replay gates and had fewer errors over 10 BPM. All three groups were
already used to judge earlier models, so a pass is not held-out evidence
and makes no claim about accuracy, other people or release. The [card
restrictions](../pulse/README.md) and release hold stay in place.

## Run the safe checks

From the repository root:

```sh
python3 -m unittest discover -s temporal_audit
python3 temporal_audit/temporal_audit.py lock
python3 temporal_audit/temporal_audit.py frozen
```

`frozen` exits 1. That is the recorded result, pinned in
[frozen-report.json](frozen-report.json).

## What is locked

[lock.json](lock.json) and the evaluator are pinned by `lock.sha256`. The
SHA-256 of that manifest is the lock id, printed by `lock`. Every mode
refuses to run when a pinned file differs. A candidate must cite the lock
id in its freeze record, so the gates cannot move after a candidate exists.
Changing a gate means a new lock commit before the candidate is frozen.

* Replay groups are ranks 23–32, 41–48 and 49–56 with control seeds
  9000–9099, 10000–10099 and 11000–11099. FIT is the same 28 ranks as v0.3
  and v0.4. Pilot ranks 3 and 5 stay excluded.
* **Ranks 57–64 and seeds 12000–12099 are reserved.** A file naming one,
  or a freeze listing one in fitting, is refused before anything is scored.
  Every output carries `holdout_eligible: false`. Opening the holdout is a
  separate decision that this evaluator never makes.
* Required baselines are single-window v0.4 (`single`, db17e90) and offline
  v0.4 (`offline`, 01f5f0c). Expanded v0.3 (`expanded`, 4b15023) is
  optional and described without gating. Each baseline file must reproduce
  its published counts in [v04-results.json](../pulse/v04-results.json).
* `pulse_audit.py` is the unchanged audit from `qxlsz/pulse-audit-v04` at
  1a8a18f. It supplies the split, pairing and integrity checks and the
  secondary gates reported for v0.4.

## Checks

Gates use pooled replay, 208 attempts per encode, against each required
baseline. CRF 43 is reported and never gated on coverage or yield.

| Check | Fails when | Needs |
|---|---|---|
| `lock` | never fails, a mismatch is refused. Warns when other frozen candidates were scored on this replay before | both |
| `baseline_replay` | a baseline file does not reproduce the published v0.4 counts or control accepts | both |
| `disjoint_splits` | a participant is scored in two groups or outside its group, a FIT or pilot rank is scored, the candidate was fitted outside FIT, or a control seed leaves its block | windows |
| `paired_encodes` | any model lacks one of the 624 scheduled attempts, repeats one, or labels differ across encodes or models | windows |
| `noise` | any of 10 negative kinds is accepted once, or any 60/90/120 BPM control is missed or not exact, in any of three blocks of 100 seeds | both |
| `coverage` | accepted readings on originals or CRF 28 fall below 90% of the baseline count. Warns on any fall | both |
| `all_window_yield` | within-5 readings per all scheduled attempts on originals or CRF 28 fall below 90% of the baseline count. Warns on any fall | both |
| `over10` | errors over 10 BPM exceed the baseline over all encodes, or on originals. Warns on a rise in any group and encode | both |
| `paired_regressions` | any reading the baseline had within 5 BPM becomes an error over 10 BPM. Warns on errors over 10 on baseline abstentions and on more within-5 readings or participants lost than gained | both |
| `aggregate_integrity` | counts, transitions and claimed statuses cannot all be true together | both |
| `improvement` | errors over 10 BPM over all encodes are not strictly fewer than the baseline | both |

Verdicts are `fail`, `no_improvement` when only `improvement` fails,
`incomplete` when a check could not run, `pass`, and `refused`. Exit codes
are 0 for pass, 1 otherwise and 2 for a refusal. The 90% retention follows
the [v0.4 protocol](../pulse/V04.md). The zero-tolerance gates follow the
[pairwise plan](../pulse/PAIR-PLAN.md), without its fixed acceptance mask.

## Frozen aggregates

`frozen` replays the gates on [pair-replay.json](../pulse/pair-replay.json)
with the last frozen proposal, pairwise reranking at ff1c44e, as candidate.
It changed no reading, so its counts equal single-window v0.4.

* Against `single` it is `no_improvement`: 20 errors over 10 BPM before
  and after, nothing corrected, withheld or new.
* Against `offline` it **fails** `over10`, 11 → 20 of 624 attempts. Coverage
  and yield warn inside the 90% bound. 13 errors fall on offline
  abstentions. No accurate offline reading became an error over 10.
* Counts in the two tracked files agree for all three earlier models,
  including the one smoothed-noise accept by expanded v0.3. The vendored
  gates reproduce the secondary statuses published for both v0.4 variants.
* Split and pairing checks are `not_run`. Aggregates cannot show them.

This matches the recorded stop in [PAIR-RESULTS.md](../pulse/PAIR-RESULTS.md).

## Interface for a later real local evaluation

Run on an authorized private checkout only. No rental, download or upload
is involved. The audit needs one JSON file per model, all scored on the
same 624 attempts and 3,900 controls:

```json
{"windows": [{"group": "replay23", "participant": 23, "window": 0, "codec": "avi", "label": 96, "bpm": null}],
 "controls": [{"group": "replay23", "kind": "shared", "seed": 9000, "bpm": null}]}
```

* One `windows` row per group, participant, window 0–7 and codec `avi`,
  `28`, `43`. Keep abstentions and structural failures as `bpm` null.
  `label` is the contact reference in BPM and must match across encodes
  and models.
* One `controls` row per group, kind and seed. Kinds are `flat`, `white`,
  `smooth`, `shared`, `mix30`, `mix50`, `mix60`, `36`, `39`, `186`, `60`,
  `90`, `120`.
* The group `independent` is read as `replay49`, so the files written by
  [export_audit.py](../pulse/export_audit.py) serve unchanged as baselines:
  `first.json` is `single`, `offline.json` is `offline`, `prior.json` is
  `expanded`.

The candidate file adds a freeze record, written when the checkpoint is
fixed and before its replay outputs exist:

```json
{"freeze": {"model": "temporal network", "commit": "<40 hex>", "checkpoint_sha256": "<64 hex>",
            "lock": "<id from the lock mode>", "fit_participants": [1, 2, 4]},
 "windows": [], "controls": []}
```

`fit_participants` lists every rank used for fitting or selection.

```sh
umask 077
python3 temporal_audit/temporal_audit.py windows \
  --baseline single=pulse/.private/windows/first.json \
  --baseline offline=pulse/.private/windows/offline.json \
  --baseline expanded=pulse/.private/windows/prior.json \
  --candidate pulse/.private/temporal/candidate.json \
  --checkpoint pulse/.private/temporal/model.safetensors \
  --out pulse/.private/temporal/audit
python3 temporal_audit/temporal_audit.py aggregates pulse/.private/temporal/audit/public-<tag>.json
```

`--out` must lie under a `.private/` directory. `--checkpoint` is optional,
is only hashed, and must match the freeze. Three files are written:

* `report-<tag>.json` is **private**. It holds findings that name
  participants, participant sign tests and the vendored metrics with MAE.
* `public-<tag>.json` holds group counts, paired transitions, control
  counts and statuses with finding counts. It has no participant rows,
  labels, estimates or error magnitudes. It is the only file meant to be
  shared and the input of `aggregates`.
* `receipts.json` logs each scoring with the input digests.

For isolation, extract the audit at its commit and run it from there, as
for v0.4: `git archive <commit> temporal_audit pulse/v04-results.json
pulse/pair-replay.json | tar -x -C <dir>`.

## Grouped development

`development.py` applies the same locked gates to grouped FIT development,
before any replay. It takes the 28 FIT ranks in four rank-modulo folds,
224 attempts per encode, and one block of controls on seeds 0–99. Rows use
the format above with `group` set to `fold0`–`fold3` by rank modulo four,
and `development` for controls. No freeze record is needed. The baseline
is v0.4 with frozen settings and fold-specific refits. It must reproduce
the single-window counts in [pair-development.json](../pulse/pair-development.json),
which also supplies the baseline control counts. Any rank outside FIT is
refused. `--reported` compares a score log in the temporal branch's
schema with the recomputed counts and flags control kinds it left out.

```sh
python3 temporal_audit/development.py --baseline .private/dev/v04.json \
  --candidate .private/dev/temporal.json --reported .private/dev/score.log --out .private/dev/audit
```

A development result is a diagnostic. It opens neither replay nor holdout.

## Hybrid v0.5 development

`hybrid.py` audits the v0.5 hybrid on grouped FIT development against
single-window v0.4. It is locked by `hybrid.sha256`, which pins
[hybrid-lock.json](hybrid-lock.json), the evaluator, `development.py` and
the temporal lock above. The SHA-256 of that manifest is the hybrid lock
id, printed by `python3 temporal_audit/hybrid.py lock`. The lock was
committed before any hybrid output existed.

The input is one private file of derived outputs, schema `hybrid-pairs/1`.
It holds no frames, traces, features or weights:

```json
{"schema": "hybrid-pairs/1",
 "freeze": {"model": "v0.5 hybrid", "commit": "<40 hex>", "lock": "<hybrid lock id>",
            "folds": {"fold0": {"checkpoint_sha256": "<64 hex>", "fit_participants": [1, 2, 6]},
                      "fold1": {}, "fold2": {}, "fold3": {},
                      "full": {"checkpoint_sha256": "<64 hex>", "fit_participants": [1, 2, 4]}}},
 "windows": [{"participant": 1, "window": 0, "codec": "avi", "label": 96, "fold": "fold1",
              "v04": 95, "hybrid": 96}],
 "controls": [{"kind": "shared", "seed": 0, "fold": "full", "v04": null, "hybrid": null}]}
```

* 672 `windows` rows, one per FIT rank, window and encode. `fold` names
  the model that produced both estimates. `fit_participants` lists every
  rank used to fit or select that model. A `temporal` column is optional
  and only described.
* 1,300 `controls` rows, 13 kinds on seeds 0–99, scored by the full refit.
* The rows are adapted to the grouped development format, so every check
  in the table above runs unchanged. Four checks are added:

| Check | Fails when |
|---|---|
| `fixed_coverage` | the hybrid accepts any attempt v0.4 abstained on, or withholds any v0.4 reading |
| `fold_exclusion` | a window was not scored by its rank-modulo fold model, a model lists a participant it scores, or lists a rank outside FIT. Models sharing a checkpoint share their fit lists |
| `encode_yield` | within-5 readings on originals, CRF 28 or CRF 43 fall below v0.4 |
| `encode_over10` | errors over 10 BPM on originals, CRF 28 or CRF 43 exceed v0.4 |
| `baseline_controls` | given v0.4 control outputs do not reproduce the tracked accepts. Warns when none are given |

```sh
python3 temporal_audit/hybrid.py pairs .private/hybrid/pairs.json --out .private/hybrid/audit
```

`report-<tag>.json` is private. `public-<tag>.json` holds counts only.
`receipts.json` logs each scoring, and a later candidate scored under the
same lock gets a `lock` warning, because it was chosen on these
participants. A pass sets `decision` to `may_propose_replay`. Replay and
the holdout stay closed either way. The fit lists and checkpoint digests
are declarations. This audit cannot verify them against weights or data.

### Recorded hybrid result

Two candidates from `qxlsz/hybrid-v05` were scored under hybrid lock
`45b5b56b…`, committed at 51a8fec before either file existed. Both
**fail**. The decision is **stop**. Replay and the holdout stay closed.
Counts are in [hybrid-report.json](hybrid-report.json), accepted / within
5 / over 10 BPM of 224 attempts per encode.

| Encode | v0.4 | `hybrid-v05-both` (ff72436) | `hybrid-v05-concentration` (bcde146) |
|---|---:|---:|---:|
| Original | 101 / 95 / 1 | 101 / 95 / 1 | 101 / 94 / 2 |
| CRF 28 | 53 / 49 / 3 | 53 / 49 / 3 | 53 / 49 / 3 |
| CRF 43 | 4 / 1 / 2 | 4 / 1 / 2 | 4 / 1 / 2 |

* Both kept the v0.4 acceptance mask on all 672 attempts, reproduced the
  tracked v0.4 counts, declared clean rank-modulo fold exclusion, rejected
  all 1,000 negative controls of 10 kinds and recovered 300 of 300
  positives exactly.
* `hybrid-v05-both` changed 20 accepted readings. On originals it
  corrected one large v0.4 miss and turned one reading v0.4 had within 5
  BPM into an error over 10. Large errors stay 6 → 6, so `improvement` and
  `paired_regressions` fail. No encode lost yield or gained large errors.
* `hybrid-v05-concentration` was scored second on the same participants
  and carries the `lock` warning. It changed 7 readings, corrected nothing
  and added one large error on originals from an accurate v0.4 reading,
  6 → 7. `over10`, `improvement`, `paired_regressions`, `encode_yield` and
  `encode_over10` fail.
* All large v0.4 misses on CRF 28 and CRF 43 persisted in both.
* These are single readings on 28 participants. Neither result says
  anything about replay, other people or release.

## Gaps

* No candidate exporter exists. The temporal branch must write its rows in
  the format above with the same labels, timing and encodes as
  `export_audit.py`.
* The freeze record is a declaration. The audit checks its form, the lock
  id and optionally the checkpoint bytes. It cannot prove when a model was
  frozen, which ranks or seeds it saw, or data from outside these ranks.
* Rank assignment, packet counts and label alignment stay with
  `verify_pairs.py` on private data. Controls are audited as reported.
* Counts are small and correlated across windows and encodes. Single
  readings flip gates. Participant sign tests have little power.
* Gates pool the three groups. Per-group changes only warn.
* Error magnitudes, RMSE and bias are not published. Vendored MAE with
  single-window suppression stays in the private report.
* Runs locally on demand. No CI is configured.
