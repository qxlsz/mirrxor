# The next ratchet lock, for review

The complete patch for the next [ratchet](../../ratchet/README.md) lock, in
four files that apply in order to 657ffef. An [independent
review](#independent-review) of parts 2 to 4 found that it is **not ready to be
locked**.

**Nothing here is active.** This tree still runs the ratchet of lock
`9a56a409…`. The judge, the audit locks, the scoring rules, the evidence and
the ledger are unchanged, no trial was run and nothing was approved. All
tests use invented rows and tracked public files in throwaway copies.

| File | What it does | Origin |
|---|---|---|
| [1-proposed.patch](1-proposed.patch) | Closes nine gaps, first of all a crashed audit that keeps another trial's report | `qxlsz/sprint-freeze` at 2f1915c, byte for byte |
| [2-five-additions.patch](2-five-additions.patch) | The five additions from [the review](../../ratchet/README.md#next-lock) | this branch |
| [3-witnessed-runs.patch](3-witnessed-runs.patch) | Rejects a candidate without a witnessed run | this branch |
| [4-ledger-anchor.patch](4-ledger-anchor.patch) | Closes the old ledger and anchors the next one to it | this branch |

Only `ratchet.py`, `relock.sh` and `test_ratchet.py` change, and the relock
rewrites `ratchet.sha256`. No threshold changes. Part 1 makes three gates and
the parent check stricter about reports that contradict themselves, runs left
off the manifest and candidates named like the baseline.

## Independent review

Parts 2 to 4 at 7e8b13b, reviewed on 2026-12-29 by another agent session. The
tests are in [test_review.py](test_review.py).

**Decision: do not cut the lock with these four parts.** They fix what they
set out to fix, and all 21 checks pass. But a trial can still be `eligible` on
work that is not its own, and three faults are new. A fifth part should first
pass the 20 tests marked `known_defect`. Repairing this after the cut would
take a third ledger, and part 4 can look back over only one.

**Claim under review.** With the four parts an `eligible` outcome rests on the
trial's own audit. Overlaps, kills and a full disk lose neither an attempt nor
the ledger. The old ledger stays checked.

**Decisive test.** Two manifests name one evidence path, as after copying one
and changing only its id. That is refused only once a report is there, so two
runs that overlap both start. The faster one gains a reading and leaves its
report. The audit of the slower one crashes. The slower trial is recorded as
`eligible` on that report, `verify` passes, and an approval makes it the
baseline. Had this and the other overlaps ended in `rejected`, the rest could
have been listed as known limits and the lock cut now.

### What still goes wrong

Each row has a test. "The same" means that the active ratchet of 657ffef has the
fault too. The three faults that are new with the four parts are in bold.

| A trial is `eligible` on work that is not its own | At 657ffef | With the four parts |
|---|---|---|
| Two manifests name one evidence path, and the slower audit crashes | `eligible` on the other's report | the same |
| Two runs get one `--work` while it is still empty. Nothing crashes | the one without a gain is `eligible` on the other's rows | the same |
| The adapter leaves a report at the evidence path, and the audit crashes | `eligible` | the same |
| Somebody edits the source checkout while the run trains | `eligible`, with `source_verified: true` | the same |
| The adapter is not in the trial commit | `eligible`, and no entry says which command ran | the same |

| An attempt or the ledger is lost | At 657ffef | With the four parts |
|---|---|---|
| Two outcomes are recorded within about 3 ms | the ledger no longer reads. Both runs reported `appended: true` | the same, and part 4 adds the moment when the new ledger starts |
| The disk fills while a ledger line is written | the ledger no longer reads. The run reported `appended: true` | the same |
| The disk fills while the audit rewrites its log | every later trial is rejected unscored | the same |
| One trial is started twice, and the first start ends last | it overwrites the recorded report, and `verify` fails | the same |
| An approval arrives during a run | that run cannot be recorded | the same, and `verify` then fails with no command to clear it |
| An approval is killed between its two entries | it can never be finished, and `verify` passes | the same |
| The report cannot be written, here because the id has 247 letters | recorded | **no ledger entry** |
| Power is lost after the ledger is written | the report it cites may be gone | the same |

| An alarm stays silent | At 657ffef | With the four parts |
|---|---|---|
| `verify` fails and a reviewer approves | the baseline moves | the same |
| An old report or manifest is changed or deleted | `verify` fails | **`verify` passes** |
| The old ledger is rewritten before `relock.sh` runs | the ratchet's tests fail | **the tests pass, and the new lock pins it** |
| Six candidates are scored and nobody records them | `verify` passes | the same. Part 1 notices even one, but part 4 adds the six old candidates to the count |
| The rows are replaced while the audit runs | no entry names the rows that were scored | the same |
| The audit's cached bytecode is replaced. This takes a hostile adapter | the lock passes, and the altered audit runs | the same |

**How likely.** The tests force these moments. With nothing forced, two whole
runs started together broke the ledger in 44 of 50 rounds, two runs with one
`--work` gave the false `eligible` in 23 of 65, and three audits at once lost an
entry of their shared log in 13 of 20. Those runs are invented and take under a
second. Training runs of different length would rarely end within 3 ms of each
other. A batch of equal ones might.

**On a disk that is really full,** an HFS+ volume took 1,959 of the 5,350 bytes
of a ledger line. An APFS volume, the kind this repository is on, refused the
line and left the ledger whole.

**Repeating the audit is not enough.** The [advice for
now](../../ratchet/README.md#next-lock) exposes the first and third row of the
first table and not the other three. In the second, the work directory holds
the other trial's rows, and the repeated report was the same in 15 of 15 cases.

### What holds

* A run killed at any of 24 steps leaves a ledger that reads. The trial can then
  be run again or recorded.
* None of 17 damaged or contradictory audit outputs becomes evidence. Part 1
  alone keeps 12 of them.
* The steps under [Cutting the lock](#cutting-the-lock) work on the tracked v0.4
  evidence. The old ratchet still recomputes all seven outcomes afterwards.
* The table under [Run it](#run-it) is right, including the 25 tests of the
  proposal.

### Labels and participant coverage

These are two different gaps, and no change to the ratchet closes either one.

| | Labels | Participant coverage |
|---|---|---|
| What was shown | Moving the label of one window by 30 BPM turns `rejected` into `eligible`. The outputs are the same | Two candidates have the same public report. One reads 28 of 28 people and the other 20. Both are `eligible` |
| Who can notice | Only someone with the original labels. The exporter writes them next to its own estimates, so the rows prove nothing | Whoever has the private rows. The public report cannot show it |
| What would settle it | A digest of the labels, published before the trial by someone other than the exporter | A count, in the audit, of the people whom v0.4 reads and the candidate does not |
| What stays open then | Whether the labels are right | How many people may be left out |

Neither remedy sees the other gap, and repeating the audit sees neither. A
second try with other labels does not even count as another candidate, because
the audit tells candidates apart by their outputs. The private log does show it,
as one `outputs_sha256` with two `pairs_sha256`.

### Closest alternative

[in-toto](https://github.com/in-toto/specification/blob/master/in-toto-spec.md#44-file-formats-namekeyid-prefixlink)
records a build step as its command, the hashes of its inputs and outputs, and
its exit code (version 1.0.0, section 4.4). The ratchet's `run` record holds
three exit codes and three yes-or-no answers, so evidence is tied to its run by
file name only. Hashes of the rows and of the report, with only that report
counted, stop the decisive test. in-toto would not settle labels: a hash shows
that a file did not change, not that it is right.

For the ledger the closest is Git, which [creates a lock file, writes the new
contents there and renames it](https://github.com/git/git/blob/master/lockfile.h).
That is a trap here, because a killed run leaves the lock file behind. `append`
also has to look at what it wrote: [`write` takes only as many bytes as there is
room for](https://pubs.opengroup.org/onlinepubs/9799919799/functions/write.html).

### What a fifth part needs

* Put the hashes of the rows, the report and the command into `run`. Count only
  that report, and never replace one that is there.
* Hold a lock from reading the ledger to writing it, and write whole lines or
  nothing. [`flock`](https://docs.python.org/3/library/fcntl.html#fcntl.flock)
  ends with the process.
* Claim the work directory, and check the source again after scoring.
* Let `review` refuse while a run is in progress or `verify` fails, and write
  both its entries at once.
* Check the old evidence, the old manifests and the head of the old ledger
  against the hashes already known. Count unrecorded scorings from the first
  entry of the new ledger.
* Sync the report before the ledger cites it, and record the loss even when
  cleaning up after a failed write fails too.
* Put the audit's log back when a cut write has damaged it, and run the audit
  from its source instead of cached bytecode.

This can be done in one go. A throwaway fix, not included and not reviewed,
passes all 26 tests here, the 21 checks and 49 of the ratchet's 50. The last
one pins the exact fields of `run` and has to change. The existing overlap tests
rule out a lock that is held while the audit runs.

### Limits of this review

* The reviewer is an agent, not a person, and had read the four parts and this
  page before writing the tests. The throwaway roots and most of the invented
  rows come from [test_next_lock.py](../../ratchet/test_next_lock.py), so a
  mistake there would carry over.
* The tests show that a path exists, not how often it is taken. The list is not
  complete.
* Power was never cut. The test shows that the report is not synced before the
  ledger is.
* The 8 people left out come from one invented layout. They are not an estimate.
* One Mac with a local APFS disk. Linux and network file systems are untested.

### Next decision

For the owner: should the audit checks for labels and coverage go into the same
cut as the fifth part? The review recommends one cut. A new audit lock needs a
new ratchet lock and another ledger, and part 4 can look back over only one. The
fifth part should come from someone other than this reviewer, and only what it
changes then needs a review.

Until then approve nothing. Run one trial at a time, each with its own evidence
path and work directory.

## Run it

```sh
python3 -m unittest discover -s experiments/next-lock
```

39 tests in about 25 seconds, run on Python 3.9.6, 3.12.16, 3.13.18 and 3.15.3
on one Mac. The 13 in [test_series.py](test_series.py) build the copies,
compare the code after each part with a pinned SHA-256, run all 21 checks of
[test_next_lock.py](../../ratchet/test_next_lock.py) and the ratchet's own
suite on the result, and confirm that this tree is not activated. The 26 in
[test_review.py](test_review.py) belong to the review. **A passing suite means
that the 20 known defects are still there.** Under any other lock those 20 must
pass as ordinary tests.

By hand, from the repository root:

```sh
COPY=$(mktemp -d) && git archive 657ffef | tar -x -C "$COPY"
cp ratchet/test_next_lock.py "$COPY/ratchet/"
(cd "$COPY" && git apply "$OLDPWD"/experiments/next-lock/[1-4]-*.patch && sh ratchet/relock.sh)
(cd "$COPY" && python3 -m unittest discover -s ratchet && python3 ratchet/ratchet.py lock)
```

71 tests pass: the 21 checks and 50 in `test_ratchet.py`. The lock id in the
copy is `6365470b…`. It covers the old ledger, so it will differ if that
ledger grows before the lock is cut.

| Copy | 21 checks | `test_ratchet.py` | 25 tests of the proposal |
|---|---:|---:|---:|
| Part 1 | 6 fail | 1 of 42 fails | pass |
| Parts 1 and 2 | pass | 1 of 45 fails | pass |
| Parts 1 to 3 | pass | 1 of 46 fails | 9 change their answer |
| All four | pass | 50 pass | 10 change their answer |

The one failure expects the tracked outcomes under the current lock. Part 4
replaces that test. The nine score or record by hand, which now fails `run`
as well. The tenth expects the one failure and finds none. The 25 tests are
on the other branch and are not repeated by this suite.

## What to look at

* **Part 1 is kept as proposed.** With the other branch fetched, this prints
  nothing:

  ```sh
  git show 2f1915c:experiments/freeze/proposed.patch | cmp - experiments/next-lock/1-proposed.patch
  ```

  The first review covers part 1, and the [independent
  review](#independent-review) covers parts 2 to 4.
* **Part 2 differs from the copy described in the first review.** Attacking
  it showed three flaws, now fixed and tested. A trial with the id
  `receipts.json` replaced the shared log and blocked every later audit. A
  checkpoint that could not be read, or an audit directory that could not be
  written, lost the attempt instead of recording it.
* **Part 3.** `score` and `record` can no longer print `eligible` for a
  candidate. The baseline is still `reproduced` without a run.
* **Part 4 is code, not only a procedure.** With parts 1 to 3 alone, a new
  ledger failed `verify` on the five old reports, counted no earlier
  candidate and never named the old ledger. Leave part 4 out only together
  with another answer to that.

## The old ledger

The ratchet that wrote it can always check it:

```sh
OLD=$(mktemp -d) && git archive 657ffef | tar -x -C "$OLD"
python3 "$OLD/ratchet/ratchet.py" --root . verify --anchor 657ffef
```

Today this prints 8 entries, 7 outcomes recomputed, head `07a43b15…` and
`pass`. It keeps working after the next lock, because the old ledger, trials
and evidence stay where they are. It is then the only way to recompute the
seven outcomes, since a ratchet recomputes entries of its own lock only.

## The next ledger

The new ratchet writes `ratchet/ledger-2.jsonl`. Three things tie it to the
old one:

1. Its first entry names the old ledger. In the throwaway copy:

   ```json
   "closes": {"entries": 8, "head": "07a43b15…", "ledger": "ratchet/ledger.jsonl", "ratchet_lock": "9a56a409…"}
   ```

2. `ratchet.sha256` pins the bytes of the old ledger. Every new entry carries
   the id of that lock. If the old file changes, every mode refuses. The
   evidence and manifests it cites are not checked.
3. Once pushed, `verify --anchor <commit>` checks each ledger against Git,
   the old one with the old ratchet and the new one with the new.

A trial id of the old ledger cannot be used again, and neither can a report
recorded there be recorded by hand. Its six candidates still count as earlier
candidates, which hides up to six unrecorded scorings. Its outcomes are not
carried over as new results.

## Cutting the lock

Not done here, only rehearsed in a disposable clone. For the owner, after a
fifth part and its review:

1. Let no run be in progress, and record nothing more in the old ledger.
2. Check the old ledger as above against a pushed commit.
3. Apply the four files, run `sh ratchet/relock.sh` and both suites, and
   update [ratchet/README.md](../../ratchet/README.md): hand-recorded
   candidates, `ledger-2.jsonl`, `incomplete`, and `trial-<id>` directories.
4. Commit and push before any candidate has outputs under the new lock.
5. Record the v0.4 baseline under a new trial id. That creates the new
   ledger. Push it, and use that commit as its anchor.

This directory has then done its job. Its tests check that the tree is not
activated, so they will fail.

## Still open

**`eligible` is still not enough to approve a candidate.** Besides [labels and
coverage](#labels-and-participant-coverage) and the first table of the review,
each of these was `eligible` on invented rows with all four parts:

* An adapter that only copies files made earlier. The ratchet witnesses the
  order of the files, not how they were made.
* A ledger line written by hand with a made-up `run`. `verify` passes it.
  Only Git history shows it.

The reviewer has to use `--anchor` and read the adapter at the trial commit. That
helps only if the adapter there is what ran, which no entry shows yet.

Also open:

* A run that is killed leaves no entry by itself. `verify` can notice only when
  the audit had already logged the scoring, and with part 4 not before the
  seventh.
* Part 2 needs symbolic links. A third ledger would need part 4 to look back
  over two.
* The 21 checks and parts 2 to 4 have the same author.
