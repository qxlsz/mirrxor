# Ratchet over the v0.7 development audit

A local command that scores versioned trials against the standing baseline,
single-window Pulse v0.4, and keeps every outcome in an append-only,
hash-linked ledger. Losses are recorded like wins. Standard library only
(tested with Python 3.9.6).

**Research only, development only.** The ratchet reads public counts written
by the [locked v0.7 audit](../temporal_audit/README.md#v07-development) on
the 28 FIT participants. Those participants have been reused for every
candidate so far, so an `eligible` trial is not held-out evidence and says
nothing about accuracy, other people or release. No mode opens replay or the
holdout, publishes anything or spends anything. The
[card restrictions](../pulse/README.md) and the release hold stay in place.

## Run it

From the repository root:

```sh
python3 -m unittest discover -s ratchet
python3 ratchet/ratchet.py lock
python3 ratchet/ratchet.py verify
python3 ratchet/ratchet.py status
python3 ratchet/ratchet.py score ratchet/trials/v04.json   # exits 0, reproduced
python3 ratchet/ratchet.py score ratchet/trials/v07.json   # exits 1, rejected
```

Exit codes are 0 for `reproduced`, `eligible` or a passing `verify`, 1 for
`rejected` and 2 for a refusal. `score` writes nothing. `record` appends the
outcome to [ledger.jsonl](ledger.jsonl). Recording the same trial with the
same evidence again changes nothing, so the commands above can be repeated.

## Recorded outcomes

The baseline is unchanged: **v0.4**. Counts are accepted / within 5 BPM /
over 10 BPM of 672 scheduled attempts over all three encodes, then accepted
negative controls of 1,000 and exact positive controls of 300.

| Trial | Outcome | Readings | Negatives accepted | Positives exact |
|---|---|---:|---:|---:|
| v0.4 | reproduced | 158 / 145 / 6 | 0 | 300 |
| v0.7 | rejected | 145 / 128 / 11 | 46 | 300 |
| v0.8-clean | rejected | 145 / 128 / 11 | 46 | 300 |
| v0.8-robust | rejected | 107 / 101 / 4 | 38 | 300 |
| v0.8 | rejected | 140 / 124 / 10 | 42 | 300 |
| v0.9 | rejected | 124 / 114 / 8 | 52 | 300 |
| v0.10 | rejected | 158 / 145 / 6 | 0 | 300 |
| v0.11 | rejected | 160 / 147 / 6 | 0 | 300 |

* v0.4 reproduces its tracked counts in
  [pair-development.json](../pulse/pair-development.json) on every encode
  and control kind, in both recorded audit runs.
* v0.7 fails seven gates: `audit_checks`, `overall_yield_gain`,
  `encode_yield`, `encode_coverage`, `over10`, `matched_regressions` and
  `noise`. Its CPU and GPU runs gave the same counts and are one trial.
* The three v0.8 trials come from `qxlsz/v08-blood` at 441d1b6. Each fails
  the yield, coverage, matched-regression and noise gates. v0.8-clean has
  the same counts as v0.7. v0.8-robust lowers large errors, 6 → 4, and loses
  44 within-5 readings. All 15 checkpoint files matched their declarations.
* The v0.8 directories were filled before the ratchet saw them, so they
  were scored with `adopt` and also fail `run`. Three candidates were
  compared on the same participants. The audit reports and the ledger count
  them as earlier candidates.
* v0.9 comes from `qxlsz/v09-blood` at fbaf8d7, with its recipe committed
  at f0125af before training. It is the first trial scored with `run`: the
  ratchet saw training exit, hashed the five checkpoints before any paired
  file existed and found them unchanged after scoring. It fails six gates:
  `audit_checks`, `overall_yield_gain`, `encode_yield`, `encode_coverage`,
  `over10` and `noise`. Within-5 readings fall on originals, 95 → 85, and
  on CRF 28, 49 → 26, and rise on CRF 43, 1 → 3. Errors over 10 BPM rise
  on originals, 1 → 3, and on CRF 43, 2 → 4. On readings both models
  accept no large error was added, so `matched_regressions` passes. The
  student accepts 52 of 1,000 negative controls, none of the flat or
  out-of-band ones and 7 to 10 of each noise kind, including the four
  kinds it was trained to reject on other seeds.
* An independent recheck of v0.9 on the private files, outside the ratchet
  run, re-hashed the five checkpoints and the start checkpoint, re-ran the
  locked audit to a byte-identical public report, recounted every cell of
  the scorecard from the paired rows and recomputed all 672 window and
  1,300 control estimates from the frozen checkpoint files alone, one
  encode at a time, with no difference. Each checkpoint holds only the
  student weights and its acceptance minimum. Every participant sits in
  one fold on all three encodes and no fold model lists a participant it
  scores. Training seeds and control seeds 0 to 99 do not overlap.
* v0.10 comes from `qxlsz/v10-blood` at 349484e, with its recipe committed
  at 1857e41 before training. It was scored with `run`: the five
  checkpoints were hashed before any paired file existed and were
  unchanged after scoring. It adds a signed offset of at most 2 BPM to
  each accepted v0.4 reading and keeps every abstention. It fails one
  gate, `overall_yield_gain`: within-5 readings stay at 145 of 672. After
  rounding, the offset changed none of the 158 accepted readings and none
  of the 1,300 controls, so every count equals v0.4 on every encode and
  control kind. The largest offset before rounding was 0.24 BPM on
  windows and 0.03 BPM on controls. Four accepted v0.4 readings have an
  error of 6 or 7 BPM, the only ones a 2 BPM offset could bring within 5.
  None was rescued and none was lost.
* The recipe's diagnostic, a three-point parabola on pooled POS power, is
  not a trial and is not in the ledger. It changed 28 accepted readings:
  9 moved closer to contact, 18 moved away and 1 kept its error. No
  reading crossed 5 or 10 BPM, so its counts also equal v0.4.
* An independent recheck of v0.10 on the private files, outside the
  ratchet run, re-hashed the five checkpoints and the five fold v0.4
  rankers, re-ran the locked audit to a byte-identical public report and
  recomputed all 672 window and 1,300 control estimates, for v0.4, the
  offset and the parabola, from the frozen files with a separate
  implementation of the recipe, one encode at a time, with no difference.
  Each checkpoint holds only the two weight arrays. Every participant
  sits in one fold on all three encodes and no fold model lists a
  participant it scores. The four fold v0.4 digests equal those declared
  for v0.9 and the full-data one is the frozen v0.4 checkpoint. Inference
  takes no label. Nothing was refitted in the recheck, so which rows each
  fit used rests on the committed code and the declared lists.
* v0.11 comes from `qxlsz/v11-blood` at bbf00d2 (preregistration and code
  committed before the results commit 2c976d4, with no private data or
  weights). It keeps every v0.4 reading and adds a monotone BloodTorch
  release head over five 12 s sub-windows for withheld v0.4 attempts. The
  trainer's isolated witnessed run recorded `eligible` (hash ab84e9f2),
  while this independent audit scored the held frozen directory without
  refitting via `adopt`, so the tracked outcome is `rejected` (failing
  `run` only; all 15 scorecard, provenance and audit gates pass). The
  locked audit verdict is `no_improvement`, decision `stop`, and v0.11 is
  not approved or promoted: +2 within-5 readings on 672 development
  attempts (158 / 145 / 6 → 160 / 147 / 6; originals 101 / 95 / 1 →
  103 / 97 / 1, CRF 28 53 / 49 / 3 unchanged, CRF 43 4 / 1 / 2 unchanged;
  23 / 28 participants unchanged; 0 v0.4 readings changed or lost; 20 s
  only diagnostic 159 / 146 / 6) is non-significant and below the
  preregistered prediction of 4 to 24 releases (149 to 167 within 5).
* An independent single-process recheck of v0.11 on the held frozen files,
  with zero refitting and zero holdout access, re-hashed all five
  checkpoints and all five fold v0.4 rankers (matching v0.10 and the
  frozen v0.4 full checkpoint), confirmed every checkpoint holds only the
  declared finite weight and threshold arrays, re-ran the locked audit in
  an empty directory to a byte-identical public report (SHA-256
  `fcdc8b3fed7b...`) and recomputed all 672 window and 3,418 control
  estimates from the frozen checkpoints alone with a separate
  implementation, one encode at a time, with zero discrepancies.
* All four control suites reproduced with zero difference between v0.4 and
  v0.11: locked 0 / 1,000 negative accepts (300 / 300 positives exact),
  fresh 0 / 1,000 negative accepts (300 / 300 positives exact), paired
  shuffled FIT 109 / 518 (46 / 171 originals, 36 / 171 CRF 28, 27 / 176
  CRF 43; 25 within 5 and 70 over 10), and smoothed partly-shared noise
  143 / 300 (`smix30` 45 / 100, `smix50` 47 / 100, `smix60` 51 / 100). The
  v0.4 noise blind spot also reproduced on independent unseen seeds
  (136 / 300 on smoothed partly-shared noise seeds 2220000–2220099;
  111 / 518 including 46 / 171 originals on an alternate shuffle seed),
  confirming both suites should be added to the next audit lock.

## Gates

A candidate is `eligible` only when all of these pass. The numbers are in
[ratchet-lock.json](ratchet-lock.json). A missing, malformed or unverified
piece of evidence counts as a failure of the gate that needs it.

| Gate | Passes when |
|---|---|
| `evidence` | each report is a v0.7 development audit report and matches the digest in the manifest, if one is given |
| `provenance` | report and freeze cite the locked audit, the commit and start digest match the manifest, all five checkpoint files were hashed and are distinct, the comparator is the frozen v0.4 checkpoint |
| `boundaries` | the report keeps replay and the holdout closed |
| `identical_attempts` | both models have the same 224 scheduled attempts per encode and fold, the locked structural failures and 100 seeds per control kind, and the counts add up |
| `grouped_splits` | the audit's split and fold checks pass outright and no fold model lists more participants than its training folds hold |
| `baseline_reproduced` | the v0.4 column equals the tracked v0.4 counts and control accepts |
| `audit_checks` | no locked audit check fails or was skipped. Integrity checks may not warn |
| `overall_yield_gain` | within-5 readings over all encodes are strictly above v0.4 |
| `encode_yield` | within-5 readings do not fall on originals, CRF 28 or CRF 43 |
| `encode_coverage` | accepted readings do not fall on any encode |
| `over10` | errors over 10 BPM do not rise on any encode or overall |
| `matched_regressions` | on readings both models accept, errors over 10 BPM do not rise, and no v0.4 within-5 reading becomes one |
| `noise` | no negative control kind is accepted more often than by v0.4, which accepts none |
| `stable_positives` | every 60, 90 and 120 BPM control is accepted and exact |
| `consistent_runs` | several runs of one trial give the same counts |

These are stricter than the audit's 90% retention on coverage and yield.
The audit's `improvement` check, strictly fewer errors over 10 BPM, is
reported and not gated here. An `eligible` trial whose audit verdict is
`no_improvement` still may not be proposed for replay. That decision stays
with the audit.

## Trials

A trial is one manifest in `trials/`, schema `ratchet-trial/1`, with exactly
these keys:

```json
{"schema": "ratchet-trial/1", "id": "v0.9", "version": "v0.9", "kind": "candidate", "parent": "v0.4",
 "author": "qxlsz/v09-blood", "commit": "<40 hex>", "start_sha256": "<64 hex or null>",
 "evidence": [{"path": "ratchet/evidence/v0.9.json"}]}
```

One trial id is one attempt. A second attempt, with other outputs or another
manifest, needs a new id, and both stay in the ledger. Evidence is a public
audit report tracked in this repository. An item may add `run` to pick one
run of an audit record, `sha256` to pin the file and `start_sha256` when
runs started from different checkpoints.

## Adapter contract

`run` drives a local adapter. The adapter is any command that accepts two
stages:

```sh
<adapter> train --work W --lock <audit lock id>
<adapter> eval  --work W --lock <audit lock id>
```

* `W` is a fresh, empty directory under a `.private/` directory.
* `train` writes `W/checkpoints/fold0`, `fold1`, `fold2`, `fold3` and
  `full`, one file each with any extension, and no `pairs.json`.
* `eval` writes `W/pairs.json` in the locked `v07-pairs/1` schema of the
  [audit](../temporal_audit/README.md#v07-development), with the candidate
  estimate in the column named `v07`, `freeze.lock` set to the audit lock id
  and `freeze.commit` set to the adapter commit. It must not change the
  checkpoints.
* Both exit 0. The environment has credentials removed and
  `HF_HUB_OFFLINE=1`. `RATCHET_WORK`, `RATCHET_AUDIT_LOCK` and
  `RATCHET_LOCK` are set. This is a precaution and not a sandbox.

```sh
python3 ratchet/ratchet.py run ratchet/trials/v0.9.json \
  --work .private/ratchet/v0.9 --source ../v09-blood -- python v09/adapter.py
```

`--source` must be a clean checkout of the trial commit. The ratchet hashes
the checkpoints after `train` and again after `eval`, has
`temporal_audit/v07.py` score the paired file, copies the public counts to
the evidence path and records the outcome. A failed stage or a checkpoint
that changed is recorded as `rejected`. Private rows never leave `W`.

[example_adapter.py](example_adapter.py) is a runnable adapter on invented
numbers. Try the contract in a throwaway root, which keeps the tracked
ledger clean:

```sh
ROOT=$(mktemp -d) && mkdir -p "$ROOT/ratchet/trials" "$ROOT/src" && git -C "$ROOT/src" init -q
git -C "$ROOT/src" -c user.name=t -c user.email=t@example.invalid commit -q --allow-empty -m demo
cat > "$ROOT/ratchet/trials/demo.json" <<EOF
{"schema": "ratchet-trial/1", "id": "demo", "version": "demo", "kind": "candidate", "parent": "v0.4",
 "author": "demo", "commit": "$(git -C "$ROOT/src" rev-parse HEAD)", "start_sha256": null,
 "evidence": [{"path": "ratchet/evidence/demo.json"}]}
EOF
python3 ratchet/ratchet.py --root "$ROOT" run "$ROOT/ratchet/trials/demo.json" --work "$ROOT/.private/demo" \
  --source "$ROOT/src" -- python3 "$PWD/ratchet/example_adapter.py" --variant better
```

`adopt` takes the same manifest, `--work` and `--source` for a directory an
exporter already filled. The ratchet did not see the checkpoints frozen
before scoring, so such a trial is logged, can lose and is never eligible.

## Ledger

Each line of [ledger.jsonl](ledger.jsonl) is one entry in canonical JSON
with `seq`, the `prev` entry hash and its own `hash`. Entries hold no
timestamps, so the same trials and evidence always give the same ledger.

* `genesis` names the baseline, the audit lock and the tracked v0.4 counts.
* `outcome` holds the trial, the evidence digests, every gate with its
  detail, the verdict and the scorecard. `run` is present for adapter runs.
* `review` and `advance` are described below.

The scorecard has counts pooled over the 28 participants, per encode and
over all encodes, paired transitions and control counts per kind. It has no
participant, fold, label, estimate or error magnitude.

`verify` checks the chain, recomputes every outcome from its manifest and
evidence and checks each review and advance. `verify --anchor <rev>` also
checks that the ledger at a Git revision is a prefix of the current one.
The chain shows edits inside one file. Git history is what shows a ledger
that was rewritten whole, so run `--anchor` against a pushed commit.

## Review and advancement

`eligible` moves nothing. The baseline moves only when a review note by
someone other than the trial author approves an eligible outcome:

```json
{"schema": "ratchet-review/1", "entry": "<outcome hash>", "reviewer": "<name>", "decision": "approve",
 "ratchet_lock": "<ratchet lock id>", "checked": ["evidence", "provenance", "..."]}
```

`python3 ratchet/ratchet.py review note.json` appends the review and, for an
approval, the `advance`. `checked` must list every gate of the outcome. A
rejected outcome cannot be approved. After an advance the ratchet refuses
further trials until a new audit lock and ratchet lock name the new
baseline, since the locked audit compares against v0.4 only. An advance
opens neither replay nor the holdout.

## What is locked

`ratchet.sha256` pins [ratchet-lock.json](ratchet-lock.json), `ratchet.py`
and the audit's `v07.sha256`. Its SHA-256 is the ratchet lock id, printed by
`lock` and stored in every entry. Every mode refuses to run when a pinned
file differs. `relock.sh` rewrites the manifest for a new lock commit.

## Limits

* The gates were written after the v0.7 and v0.8 outputs existed. They
  follow the audit's direction and were not tuned to pass a candidate. No
  candidate has passed.
* The author and reviewer names are declarations. The ratchet checks that
  they differ, not who typed them.
* Fit lists and the start digest are the exporter's declarations, as in the
  audit. Hashing shows a file is the declared file, not what it was fitted
  on.
* The ratchet trusts the audit report for which rows were scored. It
  rechecks what counts can show: totals, sums over folds, structural
  failures, control totals and the tracked baseline.
* Counts are small and correlated across windows and encodes. A single
  reading can decide a gate. Every trial is selected on the same 28
  participants.
