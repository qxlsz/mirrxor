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

**Do not approve an `eligible` outcome under the current lock.** A trial can
be recorded as `eligible` on the report of another trial. No recorded outcome
is `eligible`, and none used the report of another recorded trial. See
[Next lock](#next-lock).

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
that changed is recorded as `rejected`, apart from the cases in
[Next lock](#next-lock). Private rows never leave `W`.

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

## Next lock

A review of the ratchet at 657ffef, lock `9a56a409…`, and of the patch
proposed on `qxlsz/sprint-freeze` at 2f1915c. Invented rows only. Nothing
locked or recorded has changed. The complete patch, with everything settled
below, is in [experiments/next-lock](../experiments/next-lock/README.md). It is
not applied.

**Decision: put the proposed patch into the next lock with the five additions
below, not as it stands. Until then approve nothing.** An [independent
review](../experiments/next-lock/README.md#independent-review) has since found
the complete patch not ready either. Of the 20 tests that fail there, 17 fail on
the active ratchet too. A [fifth part](../experiments/next-lock/README.md#part-5)
passes them in throwaway copies and has still to be reviewed.

**The defect.** `audit_stage` (`ratchet.py:704`) looks for the audit's report
in a directory all trials share, under a name made only of the five
checkpoint digests, and accepts exit code 1. The audit exits 1 for `fail`
and `no_improvement`. Python [also exits
1](https://docs.python.org/3/c-api/interp-lifecycle.html#c.Py_RunMain) on an
unhandled exception. A trial whose audit died therefore keeps the report of
the last trial with the same checkpoints.

**Decisive test.** Two witnessed runs share a commit and checkpoints. The
first gains six accurate readings. The second abstains on every window and
lists one attempt twice, as a reading and as an abstention, which kills the
audit. The second is recorded as `eligible` on a byte copy of the first
report. `verify` passes, and an approval makes it the baseline. Without the
first run, the same second run is `rejected`. Had it been rejected both
times, the current lock could have stayed.

The proposal expects this to be rare. Three findings say otherwise:

* v0.7 from the CPU start and v0.8-clean already share all five checkpoints.
  Each report cites its own commit, so neither came from the other.
* No crash is needed when runs overlap. If a better trial with the same
  checkpoints finishes before the ratchet copies the report, a plain copy of
  v0.4 becomes `eligible`.
* An abstention listed again with a reading is among the 50 row defects the
  proposal calls refused or rejected. Through the command line it kills the
  audit, and becomes `eligible` in the same way.

**Closest alternative.** This is a known kind of fault. GNU make describes a
failed recipe whose [target exists and looks up to
date](https://www.gnu.org/software/make/manual/html_node/Errors.html), and
its remedy is to delete the target. That is not enough here. Each fix below
was tried in a throwaway copy against the 21 tests of
[test_next_lock.py](test_next_lock.py):

| Fix | Failed | Main gap |
|---|---:|---|
| Accept exit code 0 only | 8 | drops every legitimate `fail` and `no_improvement` report |
| Compare the exit code with the verdict, and the commit | 5 | an earlier `no_improvement` can be `eligible`, and agrees with exit 1 |
| Delete the old report before the audit | 5 | overlapping runs, output cut short |
| Give each trial its own directory and share the log | 3 | output cut short |
| Read standard output and compare its verdict with the exit code | 3 | the earlier private report is overwritten |
| The proposed patch, which reads standard output unchecked | 6 | see below |
| The proposed patch with the five additions | 0 | |

**What the patch gets right.** It applies cleanly to 657ffef, and in these
tests no trial keeps the report of another, overlap included. The independent
review found two overlaps in which one still does. Legitimate `pass`, `fail` and
`no_improvement` reports are kept byte for byte, eligible or not. All seven
recorded outcomes keep their verdict and failed gates.

**What it leaves or adds.** With the patch none of these gives a false
`eligible`. They lose attempts or records, or leave a ledger that cannot
pass.

| Case | At 657ffef | With the patch |
|---|---|---|
| The disk fills while the ratchet writes the evidence | recorded loss, broken file kept | **no ledger entry**, broken file kept, trial id blocked |
| Two runs overlap and both are recorded | wrong report, `verify` passes | right reports, **`verify` fails for good** |
| A run is killed after its audit, and recorded after the next trial | `verify` passes | **`verify` fails for good** |
| The audit's output is cut short with exit 1 | broken file kept, rejected | the same |
| A checkpoint disappears during the audit | the ratchet crashes, no ledger entry | the same |
| A later trial has the same checkpoints | the earlier private report is overwritten | the same |

**Five additions:**

1. Keep the audit's output only if it parses and its verdict agrees with the
   exit code.
2. Write the evidence under a temporary name and
   [rename it](https://docs.python.org/3/library/os.html#os.replace). If that
   fails, record a loss without evidence.
3. Treat a checkpoint that is missing or cannot be read as one that changed.
4. Give each trial its own audit directory, `trial-<id>`, with the shared
   `receipts.json` linked into it.
5. In `verify`, compare `earlier_candidates` with every candidate in the
   ledger, not only the ones before. Recording a missed trial then clears
   the alarm.

With these the copy passes all 21 tests and the 25 of the proposal. Tests
marked `known_defect` must fail under the current lock and must pass under
every other.

**Settled since.** This holds in the complete patch, not in this tree:

* *Reports recorded by hand.* The proposal refuses a report it has seen, by
  file digest. The same report with other spacing was still `eligible`. The
  complete patch rejects any candidate without a witnessed run.
* *The old ledger.* Under a new ratchet lock `verify` recomputes none of the
  seven outcomes. The complete patch closes this ledger at its last entry,
  today `07a43b15…`, and starts another whose first entry names that head and
  lock. An export of 657ffef still recomputes all seven.

**Still to decide:** the audit lock. The public report does not name the
paired file it scored. Adding its SHA-256, and another exit code for a crash,
would tie evidence to its rows however the file is moved. The ratchet could
also record that digest itself, without another audit lock.

**Until then**, run one trial at a time, each with its own evidence path and work
directory. Before relying on an outcome, repeat the audit on the trial's own
paired file in an empty directory:

```sh
python3 temporal_audit/v07.py pairs W/pairs.json --out W/recheck \
  --checkpoint fold0=W/checkpoints/fold0.bin   # and fold1, fold2, fold3 and full
```

The result must equal the evidence except for `earlier_candidates` and the
`lock` check. Add `--start-sha256` if the manifest names a start. This
exposed every false `eligible` here and none of the legitimate outcomes. It does
not expose two runs that shared a work directory, a source edited during the run
or changed labels. v0.9 and v0.10 have already had it.

**Limits of this review:**

* The rows are invented. They show that these paths exist, not how often
  they occur.
* Kills, the full disk, cut output, the overlap and the missing checkpoint
  were forced with a stand-in interpreter or a file size limit.
* 19 of the tests were committed at e1e1192, before the patch was read. The
  two in `Verify` were written after it.
* The additions and the tests have the same author. They need a review by
  someone else before a lock.
* No recorded trial repeats both the commit and the checkpoints of another,
  and each exit code agrees with its verdict. For the three v0.8 trials,
  public files cannot exclude the report of an unrecorded rehearsal. All
  three were rejected, and the repeated audit above would settle it.
* With the patch, two runs that agree to the last bit cannot be recorded from
  one evidence file. Listing both counts as one run twice, and listing one
  counts as hiding the other. This has no test and needs a decision.
* One Mac. The tests, and the complete patch, pass on Python 3.9.6, 3.12.16,
  3.13.18 and 3.15.3.
* Not tested: a real power loss, and file systems without symbolic links, which
  addition 4 needs. Two ledger entries written at the same instant have since
  been tested, and break the ledger.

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
