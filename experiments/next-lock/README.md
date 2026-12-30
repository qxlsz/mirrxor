# The next ratchet lock, for review

The complete patch for the next [ratchet](../../ratchet/README.md) lock, in
seven files that apply in order to 657ffef. A [first review](#independent-review)
found parts 2 to 4 not ready, a [second one](#cross-model-review-of-part-5) found
21 defects in part 5 and a [third one](PART6_REVIEW_REPORT.md) 19 in part 6.
[Part 7](#part-7) closes these 19, one of them only when the ratchet is started
through its front door. It has had no review of its own, so **the lock is still
not to be cut**.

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
| [5-own-work.patch](5-own-work.patch) | Counts a trial on its own work only, and keeps the ledger whole | this branch, not by the reviewer |
| [6-hardening.patch](6-hardening.patch) | Closes the 21 defects of the second review and 14 that lay beside them | this branch, not by a reviewer |
| [7-hardening.patch](7-hardening.patch) | Closes the 19 defects of the third review and 20 that lay beside them | this branch, not by a reviewer |

Only `ratchet.py`, `relock.sh` and `test_ratchet.py` change, and the relock
rewrites `ratchet.sha256`. Part 7 makes `ratchet.py` executable. No threshold
changes. Part 1 makes three gates and
the parent check stricter about reports that contradict themselves, runs left
off the manifest and candidates named like the baseline.

## Part 5

Its [review](#cross-model-review-of-part-5) has since found 21 defects, which
[part 6](#part-6) closes. The rest of this section is as it was written.

Written on 2026-12-29, after the review below and by another agent session than
the reviewer's.

**Claim.** With all five parts an `eligible` outcome rests on the report that
the trial's own audit printed. Overlaps, kills, a full disk and an approval in
between do not break the ledger, and no run says it is recorded when it is not.

**Why now.** Without this no `eligible` outcome can be approved, and a repair
after the cut would take a third ledger. The patch would have been dropped if a
test had to be weakened or a recorded outcome had changed its verdict. Neither
happened.

| In throwaway copies of 657ffef | Four parts | Five parts |
|---|---|---|
| The review's 26 tests, unchanged, each as an ordinary test | 6 pass, 20 fail | **26 pass** |
| The 21 checks, unchanged | 21 pass | 21 pass |
| The 50 tests the ratchet had with part 4 | 50 pass | 49 pass unchanged. The one that pins the exact fields of `run` had to change |
| New tests: 21 in the ratchet's suite, 17 in [test_fifth.py](test_fifth.py) | | 38 pass |

None of these is an expected failure. Three of the 26 pass because labels and
coverage are still open. See [Residual issues](#residual-issues).

| What part 5 does | Tests it turns, of the 20 |
|---|---:|
| Writes the digests of the rows, the report and the command into `run`, and the committed files that the command names. Only that report counts, and none is replaced | 4 |
| Claims the trial id, the evidence path and the work directory. Refuses a review during a run | 3 |
| Holds the ledger from reading to writing. Writes files whole and synced, and an approval in one go | 6 |
| Checks the source and the rows again after scoring. Runs the audit from its source | 2 |
| Gives each audit its own copy of the log and merges it afterwards | 1 |
| Pins the head of the old ledger and compares its records. Counts only old candidates that are in the log. Reviews need `verify` to pass | 4 |

**Decisive test.** The one of the review: two trials name one evidence path, the
faster one leaves its report, and the audit of the slower one crashes. The
second start is now refused. A report that gets to the path in any other way is
not counted, because it is not the one this audit printed. The slower trial is a
recorded loss, `verify` passes and the baseline stays v0.4.

**Closest alternative.** The digests alone, which is the idea of in-toto. They
settle the decisive test and 17 of the 20. Three smaller designs, tried on the
same tests:

| Design | Defects left, of 20 | Main gap |
|---|---:|---|
| Part 5 without its locks, so digests and whole files only | 3 | Two runs with one `--work` still give a false `eligible`. Of two entries made at the same moment one is lost |
| The four parts and one lock for the whole run, which enforces today's advice | 14 | It settles only overlaps. Two other tests, one of them among the 21, need an overlap and fail |
| Part 5 with a lock file, as in Git, in place of `flock` | not counted | The file stays after a kill, and nothing can be recorded until somebody removes it |

**With nothing forced,** whole runs started together, on a busy machine:

| Bad rounds | Four parts | Five parts |
|---|---:|---:|
| Two runs: the ledger is broken or lacks one | 12 of 50 | 0 of 50 |
| Two runs with one `--work`: false `eligible` | 36 of 65 | 0 of 65 |
| Three runs: the audit's log lacks one | 5 of 20 | 0 of 20 |

**Under attack.**

* A kill at each of 326 points of a run and 45 of an approval left a ledger that
  reads, and the trial or the approval could be finished. The suite repeats the 79
  points that leave a trace.
* On a really full HFS+ volume the four parts broke the ledger and reported
  `appended: true`. Part 5 refused, and the trial could be recorded once there was
  room. APFS tore no line in either.
* Each of 29 protections was taken out in turn. The ratchet's own tests noticed
  every one.

### What changes for people

* A trial that is in progress cannot be started again or recorded by hand. Its
  evidence path and work directory are refused to others. A review is refused
  until no run is in progress in that worktree and `verify` passes.
* If something is refused as in progress and nothing seems to run, an adapter
  has outlived its ratchet. `lsof .private/ratchet/claims/*` names it.
* If the ledger cannot be written when a run ends, the run says that it is not
  recorded. Record it by hand, as a loss, or remove its report and run it again.
* `--source` has to stay at the trial commit, with no tracked file changed, until
  the run is recorded. Otherwise the run is a loss.
* An evidence path belongs to one trial for good, in any spelling that a Mac
  takes for the same file, even if that trial left no report.
* A damaged log of the audit is refused before anything runs. With parts 1 to 4
  each later trial was recorded as a loss.
* A run that ends after an approval arrived through Git is recorded. It fails
  `parent`, because the baseline has moved.

### How to review part 5

It needs somebody who wrote neither a part nor the review.

1. **Check that no test was weakened.** This prints nothing:

   ```sh
   git diff 33a7b6e -- experiments/next-lock/test_review.py ratchet/test_next_lock.py experiments/next-lock/[1-4]-*.patch
   ```

   `Before` in [test_fifth.py](test_fifth.py) runs the 26 tests on the four parts
   and expects exactly the 20 to fail, each with its own message. It also
   compares the ratchet's suite before and after, test by test.
2. **Run it**, as [below](#run-it), and make the copy by hand.
3. **Read the patch in the copy** in this order, and try to break each promise:

   | Code | Promise |
   |---|---|
   | `held`, `store`, `append` | A reader sees the old file or the new one, whatever is killed or full |
   | `Claims`, `claimed`, `admit` | Two names for one thing are one claim, and a claim lasts as long as anything of its run |
   | `outcome`, `names_report`, `run_clean` | No report counts but the one this audit printed |
   | `audit_stage`, `scorings`, `closed_among` | No scoring is lost, and no old candidate hides a new one |
   | `verify`, `review` | An alarm can be cleared by an honest entry, and an approval needs silence |

4. **Doubt these first.** They are choices, not proofs:
   * A `run` record with only the six old fields is judged without digests,
     because v0.8, v0.9 and v0.10 have such records. This ratchet never writes one.
     In `ledger-2.jsonl` it would show a line written by hand.
   * `earlier_closed` rests on the private log. `verify` only caps it at the
     number of old candidates.
   * The digests of the private rows and of the command become public, and so do
     the names of the committed files in the command.
   * `verify` can fail for a moment while a run is between storing its report and
     recording it.
5. **Decide.** If a trial can still be `eligible` on work that is not its own, or an
   attempt or entry can be lost in a way not listed under [Residual
   issues](#residual-issues), it needs another part. If not, the lock can be cut.

### Limits of part 5

* Its author is an agent and had read the review and its tests. The reviewer's
  tests came first, but the 38 new ones come from the same hand as the code.
* The same model wrote parts 2 to 4, the review and part 5, in separate sessions.
  It may have the same blind spot in all three.
* The tests show that these paths are closed, not that there are no others.
* One Mac, local disks, Python 3.9.6, 3.12.16, 3.13.18 and 3.15.3. Linux, network
  file systems and file systems without `flock` are untested.
* Power was never cut. Files are synced with `F_FULLFSYNC`, because on a Mac
  `fsync` alone leaves the order of writes to the drive (`man 2 fsync`).
* Writing a whole ledger needs room for a second copy of it. On a nearly full
  disk part 5 refuses where one more line would have fitted.

### Next decision

For the owner:

1. **Who reviews part 5?** This comes first, and best from a person or another
   model. Only part 5 needs it.
2. **What goes into the same cut?** One cut is still best, because a new audit
   lock needs another ledger and part 4 can look back over only one. The review
   wanted labels and coverage in it. Labels have two prototypes to choose from.
   [Coverage has no gate to adopt](#labels-and-coverage) since its guard failed a
   challenge. Recommended: cut once, with a check on labels, and look at coverage
   by hand in the private review until there is a gate.

Until then approve nothing. Run one trial at a time, each with its own evidence
path and work directory.

## Independent review

Parts 2 to 4 at 7e8b13b, reviewed on 2026-12-29 by another agent session. The
tests are in [test_review.py](test_review.py). The findings are kept as they were
written. [Part 5](#part-5) is the answer to them.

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

## Run it

```sh
python3 -m unittest discover -s experiments/next-lock
```

138 tests on one Mac. The 80 oldest take a few minutes. The 12 in
[test_sixth.py](test_sixth.py) and the 19 in [test_seventh.py](test_seventh.py) take
ten to twenty minutes each on a busy machine, because they repeat the others on six and
on seven parts, one after the other. [Results of part 7](#results-of-part-7) has the counts
for Python 3.9.6, 3.12.16, 3.13.18 and 3.15.3. One of them alone:

```sh
python3 -m unittest discover -s experiments/next-lock -p test_seventh.py -k Third
```

* The 13 in [test_series.py](test_series.py) build the copies, compare the code
  after each part with a pinned SHA-256, run all 21 checks of
  [test_next_lock.py](../../ratchet/test_next_lock.py) and the ratchet's own suite
  on the result, and confirm that this tree is not activated.
* The 26 in [test_review.py](test_review.py) belong to the review and are as it
  committed them. Under the lock it reviewed, 20 of them expect a defect. Under
  any other lock, as here with five parts, they are ordinary tests.
* The 17 in [test_fifth.py](test_fifth.py) belong to part 5.
* The 24 in [test_part5_review.py](test_part5_review.py) belong to the second
  review. 21 of them expect a defect of five parts.
* The 12 in [test_sixth.py](test_sixth.py) belong to part 6. They run all of the
  above once more on six parts, one process after the other, and take part 6 to
  pieces.
* The 27 in [test_part6_review.py](test_part6_review.py) belong to the third
  review. 19 of them expect a defect of six parts. They need a C compiler.
* The 19 in [test_seventh.py](test_seventh.py) belong to part 7. They run all of the
  above once more on seven parts and take part 7 to pieces.

By hand, from the repository root:

```sh
COPY=$(mktemp -d) && git archive 657ffef | tar -x -C "$COPY"
cp ratchet/test_next_lock.py "$COPY/ratchet/"
(cd "$COPY" && git apply "$OLDPWD"/experiments/next-lock/[1-7]-*.patch && sh ratchet/relock.sh)
(cd "$COPY" && python3 -m unittest discover -s ratchet && ./ratchet/ratchet.py lock)
```

150 tests pass: the 21 checks and 129 in `test_ratchet.py`. The lock id in the
copy is `1672af84…`. If the old ledger grows before the lock is cut, `lock`
refuses until `CLOSED_HEAD` in `ratchet.py` names its new last entry.

| Copy | 21 checks | `test_ratchet.py` | 25 tests of the proposal |
|---|---:|---:|---:|
| Part 1 | 6 fail | 1 of 42 fails | pass |
| Parts 1 and 2 | pass | 1 of 45 fails | pass |
| Parts 1 to 3 | pass | 1 of 46 fails | 9 change their answer |
| Parts 1 to 4 | pass | 50 pass | 10 change their answer |
| Parts 1 to 5 | pass | 71 pass | 11 change their answer |
| Parts 1 to 6 | pass | 103 pass | not repeated |
| All seven | pass | 129 pass | not repeated |

The one failure expects the tracked outcomes under the current lock. Part 4
replaces that test. The nine score or record by hand, which now fails `run`
as well. The tenth expects the one failure and finds none. The eleventh damages
the audit's log and expects a recorded loss, and part 5 refuses that run before it
starts. The 25 tests are on the other branch and are not repeated by this suite.

## What to look at

* **Part 1 is kept as proposed.** With the other branch fetched, this prints
  nothing:

  ```sh
  git show 2f1915c:experiments/freeze/proposed.patch | cmp - experiments/next-lock/1-proposed.patch
  ```

  The first review covers part 1, and the [independent
  review](#independent-review) covers parts 2 to 4, the [cross-model
  review](#cross-model-review-of-part-5) part 5 and [another
  one](PART6_REVIEW_REPORT.md) part 6. For part 7 see [How to review part
  7](#how-to-review-part-7).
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

2. `ratchet.sha256` pins the bytes of the old ledger, and `ratchet.py` names its
   last entry. Every new entry carries the id of that lock. If the old file
   changes, every mode refuses. `verify` compares the evidence and manifests it
   cites with the digests it holds.
3. Once pushed, `verify --anchor <commit>` checks each ledger against Git,
   the old one with the old ratchet and the new one with the new.

A trial id of the old ledger cannot be used again, and neither can a report
recorded there be recorded by hand. Its six candidates still count in
`prior_candidates`. They excuse an earlier scoring only if the run found them in
the audit's log, which starts empty in a new worktree. Its outcomes are not
carried over as new results.

## Cutting the lock

Not done here, only rehearsed in a disposable clone. For the owner, after a
review of part 7:

1. Let no run be in progress, and record nothing more in the old ledger.
2. Check the old ledger as above against a pushed commit. If it has grown, put
   its new last entry into `CLOSED_HEAD` in `ratchet.py`.
3. Apply the seven files, run `sh ratchet/relock.sh` and both suites, and
   update [ratchet/README.md](../../ratchet/README.md): hand-recorded
   candidates, `ledger-2.jsonl`, `incomplete`, `trial-<id>` directories, the
   fields of `run`, and what changes for people, with [part
   5](#what-changes-for-people), with [part 6](#what-changes-with-part-6) and with
   [part 7](#what-changes-with-part-7).
4. Commit and push before any candidate has outputs under the new lock.
5. Record the v0.4 baseline under a new trial id. That creates the new
   ledger. Push it, and use that commit as its anchor.

This directory has then done its job. Its tests check that the tree is not
activated, so they will fail.

## Residual issues

Parts 5 to 7 do not settle these. **`eligible` is still not enough to approve a
candidate.** Each was seen on invented rows with five parts, unless it says
otherwise. The limits of [part 6](#limits-of-part-6) and [part
7](#limits-of-part-7) come on top.

### Labels and coverage

No ratchet can close these by itself, because it reads a public report. The
[review](#labels-and-participant-coverage) shows both, and its three tests in
`Trust` still pass.

* **Labels.** Moving the label of one window turns `rejected` into `eligible`.
  * *Depends on* somebody other than the exporter who has the original labels and
    fixes them before the trial starts, and on a lock that asks for that. Part 5
    names the scored rows by digest, so a check can be made on exactly those rows.
    Nobody makes it yet.
  * *Where it stands.* Two prototypes on invented rows. One freezes a reference
    manifest before the adapter runs (`qxlsz/sprint-label-integrity` at ce8ac16).
    The other joins the labels only after the candidate has run
    (`qxlsz/sprint-blind-eval` at 2a48706). Its review found it not ready (62512ce),
    and so did the review of its repair (cc42f3c, of dd7d104). Both recommend the
    manifest of ce8ac16 with a plain repeat of the run.
* **Coverage.** 28 of 28 people read and 20 of 28 give the same public report.
  * *Depends on* a rule in a new audit lock, with a limit that the owner sets before
    the next candidate has outputs.
  * *Where it stands.* A guard was tried and should not be adopted
    (`qxlsz/sprint-coverage-review` at 37d0754). It fails up to 7.7% of harmless
    candidates, passes when 3 of 4 covered people lose everything, and its public
    tables give hidden counts back. A rule computed from v0.4 alone met that review's criteria on
    synthetic panels. It is recommended there for private review and not as a gate.

Neither remedy sees the other gap. None of this work was tried together with the
five parts, and it is quoted here, not checked.

### What the ratchet cannot witness

The reviewer of a trial has to read the adapter at the trial commit, and use
`--anchor` against a pushed commit.

| Still `eligible`, or still passes `verify` | What the entry shows |
|---|---|
| An adapter that is not in the trial commit, or that only copies files made earlier | `adapter: []` if the command names no committed file |
| A committed adapter that calls a file Git ignores or does not track. With parts 6 and 7 this no longer works for a module that Python imports from the source | only the committed file |
| A source that is edited and put back within one stage, seen for `eval` | nothing |
| A ledger line written by hand with made-up digests | nothing. Only Git history shows it |

Running the adapter from an export of the commit would settle the first three, but
adapters need their private data and packages next to them. This needs a decision.

### Where the ratchet does not look

* **A run that is killed leaves no entry by itself.** If the audit had logged it,
  `verify` fails once a later run in that worktree is recorded, and not before.
* **Locks, claims and the audit's log belong to one worktree.** An approval in
  another one does not wait for the run here. Two branches that each record a
  trial give ledgers that cannot be joined. Record trials in one place.
* **The locks are advisory.** Only this ratchet heeds them. An adapter that removes
  the audit's log while it runs is still `eligible`, and the scorings before it are
  forgotten. One that means harm could change the ledger or the audit as well. That
  was not tried.
* **For the three v0.8 trials,** public files cannot exclude the report of an
  unrecorded rehearsal. This is not new and was not tested here.
* **On exFAT `verify` fails after a run,** because macOS puts a `._` file next to
  the report. Parts 1 to 4 have this too.

### For the owner to settle

* One more accurate reading is enough for `eligible` after any number of
  candidates on the same 28 people.
* A third ledger would need part 4 to look back over two.

## Cross-model review of part 5

Independent red-team review of `5-own-work.patch` (commit `380b9fa`, authored by
Claude) conducted on disposable synthetic copies of `657ffef`, with no active
files modified and parts 1–4 plus `test_review.py` kept byte-identical.

### Decision record (pre-registered before running probes)

* **Claim and gap:** Part 5 claims that with all five parts, an `eligible`
  outcome rests strictly on the report printed by the trial's own audit,
  overlaps/kills/full-disk/approvals never corrupt the ledger, no run claims to
  be recorded when it is not, and cached bytecode cannot subvert the audit. The
  unresolved gap is that parts 2–4, the prior review, and part 5 were all
  written by the same model family; subtle bypasses around import precedence,
  deterministic temp files, symlink canonicalization, double-read TOCTOU,
  pre-refusal side effects, and Python 3.9 vs 3.13+ behavior remain untested
  independently.
* **Closest rival:** Accepting part 5 on its existing 56-test suite (13 in
  `test_series.py`, 26 in `test_review.py`, 17 in `test_fifth.py`) and cutting
  the lock immediately, vs requiring targeted hardening before the single
  irreversible ledger-2 cut (since part 4 can only look back over one closed
  ledger).
* **Value:** Finding a reproducible bypass that yields a false `eligible`,
  corrupts tracked evidence/ledger files, or breaks `verify` before the cut
  avoids needing a third ledger; conversely, confirming all attack vectors fail
  gives independent cross-model support for cutting the lock.
* **Decisive evidence:** Executable, deterministic reproductions on disposable
  copies of `657ffef` (synthetic rows only) in `test_part5_review.py`, plus
  independent reproduction of all existing suites across installed Python
  versions (`3.9.6`, `3.12.16`, `3.15.3`). Any reproducible false `eligible`,
  evidence/ledger overwrite, or claim/verify bypass flips the recommendation
  from "ready to cut" to "do not cut until fixed".
* **Decision and bounds:** Read-only against active repo state; throwaway
  copies cleaned up after runs; no private data, no real trials, no relocking
  or approvals in the active tree.

### Pre-registered attack vectors, hypotheses, criteria, and predictions

| ID | Attack vector | Target code / promise | Pre-probe hypothesis & prediction | Pass / fail criterion |
|---|---|---|---|---|
| **V1** | Baseline suite reproduction & Python 3.9/3.12/3.15 matrix (`F_FULLFSYNC` durability) | Existing suites + `sync(fd)` | Existing 56 tests (`test_series`, `test_review`, `test_fifth`) and 92 patched-copy tests (21 checks + 71 `test_ratchet`) will pass, **but** `hasattr(fcntl, 'F_FULLFSYNC')` will be `False` on Python 3.9.6 and 3.12.16, silently degrading macOS write-ordering durability despite README claims. | Fail if any existing test fails or if `F_FULLFSYNC` is silently skipped on Python 3.9/3.12. |
| **V2** | Untracked package shadowing (`temporal_audit/<mod>/__init__.py`) bypassing `pycache_prefix` & lock | `ratchet.py` imports, `audit_stage()`, `load_lock()`, `at_commit()` | An untracked package `temporal_audit/development/__init__.py` takes precedence over `development.py` even under `-E -s -X pycache_prefix=/dev/null`; `ratchet.py lock` and `at_commit` (`--untracked-files=no`) both pass, letting a blank/failing trial become `eligible` and pass `verify`. | Fail (critical) if a blank/failing trial records `eligible` while `lock`, `source_verified`, and `verify` pass. |
| **V3** | Deterministic `.part` symlink/hardlink hijack in `store()` | `store(path, data, replace=...)` | `store()` opens `.{sha(name)[:16]}.part` with `O_WRONLY\|O_CREAT\|O_TRUNC` and no `O_NOFOLLOW`/`O_EXCL`. A symlink at `.part` pointing to an existing report, `ledger-2.jsonl`, or `.private/` causes `store(..., replace=False)` to truncate/overwrite the target file and leave `ratchet/evidence/<id>.json` as a symlink. | Fail (high) if `store(..., replace=False)` overwrites another file/ledger or leaves a symlink in `ratchet/evidence/`. |
| **V4** | Symlinked subdirectory under `ratchet/evidence/` bypassing `claimed()`, `admit()`, and `verify()` | `load_trial()`, `prepare_run()`, `claimed()`, `admit()`, `alike()`, `verify()` | `ratchet/evidence/alias/t.json` (with `alias -> .`) passes `load_trial`/`prepare_run`, hashes differently in `alike()`, bypasses `claimed()` and `admit()`, breaks `verify()` on a prior no-evidence hand-recorded trial, and `alias -> <outside>` writes outside `ratchet/evidence/` undetected by `rglob('*.json')`. | Fail (high) if two paths to one file bypass `claimed()`/`admit()` or an unrecorded report escapes `verify()`. |
| **V5** | Pre-refusal `ledger-2.jsonl` creation in `admit()` and `_record()` | `admit()`, `_record()`, `open_ledger()` | Calling `run` or `record` on a refused trial (e.g. `synthetic*` in tracked root, dirty `--source`, bad `--work`, long filename) calls `open_ledger(..., create=True)` first, creating `ratchet/ledger-2.jsonl` on disk before refusing. | Fail (medium) if a refused `run` or `record` creates `ledger-2.jsonl`. |
| **V6** | `pairs.json` double-read TOCTOU during `v07.py` + empty-`logged` `rows_frozen` | `audit_stage()`, `v07.py:main()` | Because `v07.py` parses `args.pairs` then re-hashes `args.pairs` in `receipts()`, a background adapter process can swap `work/pairs.json` to `better` rows during `read_text()` and restore `copy` rows before `audit.digest()`, recording `eligible` with `rows_frozen: true` and `pairs_sha256` of `copy` rows. Also `rows_frozen` is `True` when `logged == []`. | Fail (high) if `eligible` records `rows_frozen: true` with `pairs_sha256` of `copy` rows on a `better` report. |
| **V7** | Out-of-commit execution (`--untracked-files=no`, `PYTHONPATH`) & `committed()` attribution tricks | `at_commit()`, `scrubbed()`, `committed()` | (a) Untracked module in `cwd=source` or `PYTHONPATH` hijacks an honest committed Python adapter with `source_verified: true`; (b) passing a committed file as an unused arg to an untracked script reports `adapter: ['adapter.sh']`; (c) symlinked `--source` path vs `argv` path drops committed attribution (`adapter: []`). | Fail (medium) if out-of-commit execution records `source_verified: true` with committed `adapter` or attribution silently drops. |
| **V8** | Boundary cases: uppercase `.JSON` loose report, `record` case sensitivity, `closed_among()` old-commit rehearsal, read-only `.part` recovery | `verify()`, `_record()`, `closed_among()`, `store()` | (a) `rglob('*.json')` misses `ratchet/evidence/extra.JSON` on macOS; (b) `_record()` accepts `T` after `t` (case-sensitive vs `admit()`'s `alike()`); (c) `closed_among()` excuses unrecorded rehearsals citing an old commit; (d) kill after `fchmod(0o444)` in `store()` leaves `.part` causing next `store()` to fail once with `PermissionError`. | Fail (low–medium) for each boundary where the invariant breaks. |
| **V9** | Ledger tampering, truncated/invalid JSONL, duplicate keys, approval replay, and malformed review notes | `read_ledger()`, `verify()`, `_review()` | Core hash-chain, truncated-JSONL, duplicate-key, self-approval, and approval-replay protections will hold; check whether non-hashable `checked` in a review note triggers unhandled `TypeError` (instead of `Refusal`), and whether `verify()` catches tampered `review`/`advance` fields. | Pass if core chain/replay defenses hold; fail on any replay/tampering bypass or unhandled crash. |
| **V10** | Concurrency, kill recovery, stale lock absence, and `close_fds=True` grandchild workers | `Claims`, `claimed()`, `held()`, `merge_log()` | Direct children inherit claim fds and `SIGKILL` leaves no stale lock; **but** a Python adapter spawning a background worker via default `subprocess.Popen` (`close_fds=True`) drops claim fds, allowing a new trial to reuse `--work` while the orphaned worker still mutates it. | Pass for direct child/kill behavior; fail/limit if `close_fds=True` grandchild breaks `--work` isolation after ratchet kill. |

### Verdict and lock-readiness recommendation

**Decision: do not cut the next ratchet lock yet.** Part 5 closes every one of
the 20 defects from the prior review cleanly and reproduces 100% of its claimed
test counts across Python 3.9.6, 3.12.16, and 3.15.3. However, independent
cross-model red-teaming reproduced **21 newly discovered defects** (across 9
distinct mechanisms) in [test_part5_review.py](test_part5_review.py), including
critical and high-severity integrity bypasses that produce a false `eligible`
while `lock` and `verify` pass, overwrite existing recorded evidence or destroy
`ledger-2.jsonl` via `store()`, bypass `claimed()`/`admit()` via symlinked
evidence subdirectories, and create `ledger-2.jsonl` on disk before refusing
invalid or `synthetic*` invocations. Because part 4 can anchor only one closed
ledger, cutting the lock before fixing the blockers in a targeted Part 6 would
force a third ledger.

### Independent reproduction of existing suites

All existing artifacts (`experiments/next-lock/[1-4]-*.patch`,
`experiments/next-lock/test_review.py`, `ratchet/test_next_lock.py`) were
verified byte-identical to `33a7b6e` (`git diff` = 0 lines), and active repo
files remain untouched.

| Suite (disposable copies of `657ffef`, synthetic rows only) | Python 3.9.6 | Python 3.12.16 | Python 3.15.3 |
|---|---:|---:|---:|
| Manual copy (`ratchet/test_next_lock.py` 21 checks + `ratchet/test_ratchet.py` 71 tests: 49/50 unchanged + 1 updated + 21 new) | **92 pass** (lock `63b1342a…`) | *(covered via `test_series.py`)* | *(covered via `test_series.py`)* |
| Existing `experiments/next-lock` (`test_series.py` 13 + `test_review.py` 26 + `test_fifth.py` 17; `test_fifth.py` + `test_ratchet.py` new = 38) | **56 pass** | **56 pass** | **56 pass** |
| New cross-model suite (`test_part5_review.py`: 21 `@known_defect` reproductions + 3 holding verification tests) | **24 pass** | **24 pass** | **24 pass** |
| Combined `experiments/next-lock` discovery | **80 pass** | **80 pass** | **80 pass** |

### Pre-registered vector outcomes and reproduced defects

| ID | Outcome | Severity | Summary of empirical result (reproduced in [test_part5_review.py](test_part5_review.py)) |
|---|---|---|---|
| **V1** | **Holds** *(prediction refuted)* | — | Existing 56 + 92 tests pass on Python 3.9.6, 3.12.16, and 3.15.3. Contrary to pre-probe hypothesis, `fcntl.F_FULLFSYNC` (`51`) IS present on all three macOS Pythons. |
| **V2** | **Reproduced** (1 test) | **Critical** | Creating an untracked package `temporal_audit/development/__init__.py` shadows locked `development.py` even under `-E -s -X pycache_prefix=/dev/null`. `ratchet.py lock` passes (`63b1342a…`), `at_commit()` passes, a non-improving `copy` trial records **`eligible`**, and `verify` passes. |
| **V3** | **Reproduced** (4 tests) | **High** | `store()` uses a deterministic temp path `.{sha(name)[:16]}.part` opened with `O_WRONLY\|O_CREAT\|O_TRUNC` and no `O_NOFOLLOW`/`O_EXCL`. A symlink or hardlink at `.part` lets `store(..., replace=False)` overwrite another trial's recorded report, destroy `ratchet/ledger-2.jsonl`, or leave `ratchet/evidence/<id>.json` as a symlink into `.private/` (which records `eligible` and passes `verify`). |
| **V4** | **Reproduced** (3 tests) | **High** | `load_trial()`, `prepare_run()`, `claimed()`, `admit()`, and `verify()` inspect lexical paths without rejecting symlinks or canonicalizing. `ratchet/evidence/alias -> .` bypasses `claimed()` (concurrent valid trials collide and the slower trial loses its report) and `admit()` (reuses a recorded no-evidence path, breaking `verify`). `ratchet/evidence/out -> <outside>` writes public reports outside `ratchet/evidence/` and hides unrecorded JSON files from `rglob('*.json')`. |
| **V5** | **Reproduced** (2 tests) | **Medium–High** | `admit()` and `_record()` call `open_ledger(..., create=True)` before `recordable()` and `prepare_run()`. Refused invocations (e.g., dirty `--source`, or `record` of `synthetic-probe` on a tracked copy) create `ratchet/ledger-2.jsonl` with a genesis entry on disk before refusing. |
| **V6** | **Reproduced** (2 tests) | **High** | (a) `v07.py` reads `args.pairs` twice (`read_text()` then `audit.digest()` after `audit_pairs()`) from mutable `work/pairs.json`; swapping `pairs.json` to `better` for the first read and back to `copy` before the second records **`eligible`** with `rows_frozen: true`, `pairs_sha256` equal to untouched `copy` rows, and `verify: pass`. (b) `rows_frozen` evaluates to `True` even when `logged` is empty `[]`, allowing a stripped `receipts.json` entry to still record `eligible`. |
| **V7** | **Reproduced** (2 tests) / **1 Hold** | **Medium** *(threat-model boundary)* | (a) `--untracked-files=no` + `cwd=source` (and unstripped `PYTHONPATH`) lets an untracked `json.py` in `source` hijack an honest committed Python adapter with `source_verified: true`, `adapter: ['adapter.py']`, `eligible`, and `verify: pass`. (b) Passing a committed filename as an unused dummy argument to an untracked wrapper script records `adapter: ['honest.sh']` and `eligible`. (c) **Holds** *(prediction refuted)*: symlinked `--source` still records `adapter: ['committed.sh']`. |
| **V8** | **Reproduced** (4 tests) | **Low–Medium** | (a) `verify()`'s case-sensitive `rglob('*.json')` misses unrecorded `ratchet/evidence/unrecorded.JSON` on macOS. (b) `_record()` checks `trial['id']` case-sensitively (unlike `admit()`'s `alike()`), accepting `MIXED` after `mixed`. (c) `closed_among()` excuses up to `prior(past)` unrecorded rehearsals in a fresh worktree if they cite an old closed-ledger commit. (d) A kill after `os.fchmod(fd, 0o444)` in `store()` leaves a read-only `.part` file that causes the next `store()` to fail with `PermissionError`. |
| **V9** | **Core Holds** / **2 edge defects** | **Low–Medium** | Core hash-chain, truncated JSONL, invalid UTF-8, duplicate JSON keys, self-approval, and approval-replay defenses **hold**. Edge defects: (a) a review note with non-hashable `checked` (`[{}]`) crashes the CLI with an unhandled `TypeError` instead of `Refusal`; (b) `verify()` does not check `ratchet_lock` on `review`/`advance` entries or `target['baseline'] == entry['from']` on `advance`. |
| **V10** | **Reproduced** (1 test) | **Low–Medium** *(architectural limit)* | Direct child fd-inheritance and `flock` release on `SIGKILL` **hold**, but a Python adapter spawning a worker via default `subprocess.Popen` (`close_fds=True`) does not pass `claims.fds` to grandchildren; killing ratchet + adapter frees `--work` while the grandchild still runs. |

### Minimal Part 6 fixes needed before cutting the lock

1. **Block import shadowing (V2):** In `load_lock()` and before importing/invoking `temporal_audit` modules, load pinned modules directly by verified path (`importlib.util.spec_from_file_location`) or refuse if any unexpected directory/package/extension (`.so`, `__init__.py`, extra `.py`) exists in `temporal_audit/` or `ratchet/`.
2. **Harden `store()` (V3, V8d):** Use a randomized temp filename created atomically with `os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW` (e.g. `tempfile.mkstemp` or `os.open` with random hex), `os.fchmod` after writing or clean up via `unlink` before creation, and for `replace=False` use atomic `os.link(part, path)` + `os.unlink(part)` (with `O_NOFOLLOW` / `is_symlink()` check) so an existing file or symlink can never be overwritten or substituted.
3. **Reject symlinks and canonicalize evidence paths (V4, V8a):** Reject any symlink component from `root/ratchet/evidence` down to `target` in `prepare_run()`, `read_evidence()`, and `store()`, resolve paths under `(root/'ratchet'/'evidence').resolve()`, key `claimed()` and `admit()` on canonical relative paths, and make `verify()`'s loose-report check case-insensitive (`path.suffix.lower() == '.json'` or all regular files under `ratchet/evidence/`) and flag symlinks.
4. **Stop pre-refusal ledger creation (V5):** Call `open_ledger(ledger, lock, create=False)` in `admit()`, and in `_record()` run `recordable()` and duplicate checks before creating a new `ledger-2.jsonl`.
5. **Close the `pairs.json` double-read window and empty-log `rows_frozen` (V6):** Copy `work/pairs.json` into a ratchet-owned private temp file (`0o400`) before hashing and passing that copy to `v07.py` (so adapter background helpers cannot mutate what `v07.py` reads), and require `len(logged) == 1` (or an explicit audit-logged digest) for `rows_frozen` on real runs (note: if requiring `len(logged) == 1`, verify compatibility with `test_review.py::Output.test_only_a_whole_report_that_agrees_with_the_exit_code_is_kept` whose stub prints stdout without writing `receipts.json`).
6. **Close small boundary defects (V8b, V8c, V9):** Use `alike()` for trial id comparison in `_record()`; validate `all(isinstance(g, str) for g in note['checked'])` in `_review()`; validate `ratchet_lock` on `review`/`advance` and `target['baseline'] == entry['from']` in `verify()`; and document V7/V10 (untracked files in `source`, `PYTHONPATH`, `committed()` arg heuristics, and `close_fds=True` grandchildren) or tighten `at_commit()` / `scrubbed()` (`PYTHONPATH`).

### Limits of this cross-model review

* Tested on one macOS host (APFS, Python 3.9.6, 3.12.16, 3.15.3) with synthetic
  rows and disposable copies of `657ffef`; Linux (case-sensitive ext4), network
  filesystems, and real power loss were not tested.
* V6a uses an audit-hook shim around `v07.py` to hit the deterministic window
  between `v07.py`'s `read_text()` and `audit.digest()` without race flake; on a
  live system exploiting it requires a concurrent writer (such as an adapter
  background process) winning a ~15–50 ms window.
* Like the prior reviews, this review is bounded by the attack vectors conceived
  and executed; absence of other reproductions does not prove completeness, and
  labels/participant coverage remain open as documented under [Residual
  issues](#residual-issues).

## Part 6

Its [review](PART6_REVIEW_REPORT.md) has since found 19 defects, which
[part 7](#part-7) closes. The rest of this section is as it was written.

### Design and criteria

Locked on 2026-12-29 on top of 9a43407, before a line of the patch was written.
This text stays as it is, and results go below it. Read first: this page, the
five parts and the tests of both reviews. Tried first: the platform (hard links,
renames, import paths, process groups, Git indexes) and eleven probes of part 5,
listed as N1 to N11.

**Decision record**

* **Claim and gap.** With six parts none of the 21 reproduced defects is left, and
  none of eleven neighbours found while planning. Every older promise still holds.
  The gap: the review shows the defects and proposes fixes that nobody has tried.
* **Closest rival.** The fixes as the review words them. Three of them contradict
  its own tests or older ones, see [below](#where-the-design-leaves-the-proposal).
  A stronger rival is to run each adapter as another user on an export of its
  commit. It would settle more, but adapters read private data and packages next
  to them, so it needs a decision of the owner.
* **Value.** Part 4 can look back over one ledger only, so whatever is found after
  the cut costs a third one. If part 6 holds, the review of it is the last step
  before the cut. If it fails, it shows which promise the ratchet cannot keep.
* **Decisive evidence.** The 24 tests of [test_part5_review.py](test_part5_review.py),
  unchanged, as ordinary tests, together with all older suites. A single older
  test that has to be weakened would count against the patch.
* **Decision and bounds.** Write one patch, test it, record it, and stop. Invented
  rows in throwaway copies of 657ffef, one test process at a time and under 500 MB.
  The ratchet, audit, evidence and ledger of this tree are not touched. No trial,
  no approval, no lock.

**What each change must do**

| | With five parts | With part 6 |
|---|---|---|
| V2, N1, N2 | A stray package beside the audit runs in its place. An edited `v07.py` that does not check itself passes `lock`. Code from `PYTHONPATH` runs inside the ratchet | The four audit modules are loaded by their path, and no line of them runs before its bytes match the locked digests. The ratchet takes other modules only from the library. The audit starts through the same door. A stray file has no effect |
| V3, V8d, N3 | `store` writes through a link at a name known in advance, and fails on what a kill left there. The audit writes through a link in its folder, over the report of another trial | A new random name each time, opened only if nothing is there. Leftovers are removed first. A report is put in place with a hard link, which [fails on anything that is there](https://pubs.opengroup.org/onlinepubs/9799919799/functions/link.html). Each audit writes into a new folder |
| V4, V8a, N10 | A linked folder gives one report two names, or hides reports outside. `.JSON` and other endings hide one too | No trial with evidence behind a link runs or is recorded. A report is read only as a plain file. A run needs a `.json` path. `verify` finds the ending in any case and fails on links that lead out of `ratchet/evidence/` |
| V5 | A refused command starts the new ledger | The ledger starts with its first outcome, both in one write. Nothing that is refused creates it |
| V6, N4 | The audit reads the rows twice from a file that the adapter can change. `rows_frozen` is true without a logged scoring. The report may declare other checkpoints than the frozen ones | The ratchet reads the rows once and hands the audit these bytes. `rows_frozen` needs exactly one logged scoring, and of these bytes. The declared checkpoints must be the frozen ones |
| V7, N5, N6 | An untracked `json.py`, an edited file behind [`--assume-unchanged`](https://git-scm.com/docs/git-update-index) or poisoned bytecode runs as the trial commit. A script outside the commit borrows the name of a committed file | The checkout is compared with the commit itself, not with its own index. An untracked module that Python could import there is a changed source. The adapter reads no cached bytecode and keeps only those `PYTHONPATH` folders that are in the commit. `adapter` names files only if the command runs them: the program itself, or the first argument of a program that is not a script |
| V8b, N9 | `record` takes `MIXED` after `mixed`, and a synthetic trial if the root is spelled in another way | Names a Mac takes for one are one, for ids and for the root |
| V8c | Rehearsals under a commit of the closed ledger are excused | Where the audit left reports beside its log, a line counts as an old trial only if its report is the recorded one. The run says how many are not, and `verify` fails until they are recorded |
| V9, N7, N8, N11 | A malformed note, manifest or entry crashes. `verify` accepts a review or advance that `review` would not have written | Malformed input is refused, and a malformed entry is a problem. `verify` accepts only what `review` could have written, so no approval without its advance |
| V10 | A grandchild that Python [starts without the descriptors](https://docs.python.org/3/library/subprocess.html) does not keep the claims | Each stage gets a process group of its own. If the ratchet is killed, a small shell keeps the claims while anything of the group lives. A stage has ended when its group has. If something still runs 10 seconds later, the run is a loss. Ctrl-C ends the whole group |

#### Where the design leaves the proposal

* The review would refuse any unexpected file beside the audit. Its own test needs
  `lock` to pass while the stray package is there. So the file must have no effect.
* It would let the ratchet copy the rows to a private file. One of the 21 checks
  allows the ratchet no file over 9,000 bytes and needs the audit to start all the
  same. So the rows go through a pipe, and the audit's process writes the copy.
* It would flag every link. Its own test needs `verify` to pass while `alias -> .`
  is there. So only links that lead out are flagged.
* It would accept V7 and V10 as documented limits. Both are to be fixed.

**Older tests that must change, and no others.** Two of the 71 tests of the
ratchet's suite expect one entry in the ledger after nothing but refusals:
`test_a_dirty_or_other_source_is_refused_and_nothing_is_recorded` and
`test_ids_and_reports_of_the_closed_ledger_are_not_used_again`. That is V5. One
value changes in each. One of the 17 tests of part 5 lists which older tests part 5
changed, so it can hold for five parts only.

**Part 6 passes only if all of this holds,** on Python 3.9.6, 3.12.16, 3.13.18 and
3.15.3:

1. All 24 tests of `test_part5_review.py` pass unchanged as ordinary tests, and the
   21 marked ones are among them. On five parts each of the 21 fails as stated.
2. The 26 tests of `test_review.py` and the 21 checks pass unchanged. None skips.
3. 69 of the 71 tests pass unchanged. The two named above change in one value each.
4. 16 of the 17 tests of part 5 pass on six parts, unchanged. The other one passes
   on five, and on six it names exactly these two tests more.
5. The 13 tests of `test_series.py` pass with the sixth part added to its list.
   Gates, thresholds, baseline and the seven recorded outcomes stay the same. Parts
   1 to 5 and all older test files are the same bytes, and nothing here is active.
6. N1 to N11 are shown on five parts and gone on six.
7. Each protection of part 6, taken out alone, makes the ratchet's own suite fail.
8. An adapter started [as v0.9 was](https://github.com/qxlsz/mirrxor/blob/fbaf8d7d4b7d3a40af4a1796f29c6a885aba928b/v09/README.md),
   with `PYTHONPATH` folders of its commit and with `.venv`, `.private`, caches and
   data beside it, is still `eligible`.

**Dropped** if a test has to be weakened, if a gate, a threshold or a recorded
verdict changes, or if 1 to 6 need a change to the locked audit or a dependency.
**Said openly** where only a part of a defect can be closed.

**Predictions.** V10 and V8c are the least certain, because older tests pin the
other side of both. V8c will stay partial: a log without any report beside it has
to be believed, since a test of part 5 has exactly that. The rest should pass.

**Not attempted:** labels, coverage, adapters outside the commit, adapters that
leave their process group or mean harm to the ratchet itself, Linux, network
drives and lost power.

### Results

Written after the patch. The text above was pushed first, as 97d9d77.

**All eight conditions hold, on all four versions of Python.**

| Condition | With six parts |
|---|---|
| 1. Second review | All 24 tests pass unchanged, so **21 of 21 defects are gone**. On five parts each of the 21 still fails as stated |
| 2. First review and checks | 26 of 26 and 21 of 21 pass unchanged. None skips |
| 3. The ratchet's suite | 103 pass: 69 older tests unchanged, the two named above with one value changed, and 32 new ones |
| 4. Tests of part 5 | 16 of 17 pass unchanged. The other one passes on five parts, and on six it names exactly those two tests more |
| 5. The series | All 13 tests pass with the sixth part in the list. Gates, thresholds, baseline and the seven recorded outcomes are the same |
| 6. Neighbours | N1 to N11 are gone, and so are three more that turned up while writing |
| 7. Protections | 74 were taken out in turn. The ratchet's own suite noticed each |
| 8. As v0.9 | An adapter started that way is `eligible`. By hand also with the ratchet inside its source |

| Tests, one process after the other | 3.9.6 | 3.12.16 | 3.13.18 | 3.15.3 |
|---|---:|---:|---:|---:|
| Second review, six parts | 24 of 24 | 24 of 24 | 24 of 24 | 24 of 24 |
| First review, six parts | 26 of 26 | 26 of 26 | 26 of 26 | 26 of 26 |
| The 21 checks, six parts | 21 of 21 | 21 of 21 | 21 of 21 | 21 of 21 |
| The ratchet's suite, six parts | 103 of 103 | 103 of 103 | 103 of 103 | 103 of 103 |
| `test_series.py`, six parts | 13 of 13 | 13 of 13 | 13 of 13 | 13 of 13 |
| `test_fifth.py`, six parts | 16 of 17 | 16 of 17 | 16 of 17 | 16 of 17 |
| Neighbours: shown on five parts, gone on six | 14 and 14 | 14 and 14 | 14 and 14 | 14 and 14 |
| Protections taken out and noticed | 74 of 74 | 74 of 74 | 74 of 74 | 74 of 74 |
| The older files on five parts, as they are | 80 of 80 | 27 of 27 | 27 of 27 | 27 of 27 |

The 27 are the second review and the three tests that compare the parts. No process
was larger than 46 MB.

Also seen: a run or an approval that was killed at any of the points that both older
killers know could be finished. On a real exFAT volume, which has no hard links, a
report was stored whole and a second one refused. `verify` still fails there over the
`._` file that macOS puts beside it, as [before](#where-the-ratchet-does-not-look).

**What differs from the locked text**

* The rows reach the audit as an open file and not through a pipe. Python feeds a
  pipe 512 bytes at a time, which made 748 points where a run can be killed, against
  68 with five parts. There are 68 again now. The audit logs the digest of what it
  scored, and that has to be the one the ratchet took from the same file.
* A malformed entry stops every mode, as a broken chain does, and not only `verify`.
* Three more neighbours are closed. `git replace` could swap the trial commit (N12).
  `core.worktree` could show Git another folder than the one that ran (N13). With the
  ratchet under `.private/`, as for v0.9, an adapter could lead the private report
  into the tracked evidence folder (N14).
* At first, 4 of 68 protections could be taken out unnoticed. One was superfluous and
  is gone. The tests of the other three were too weak and are sharper now. Python
  3.9.6 showed one more weak test, because Apple keeps cached bytecode elsewhere.

**The predictions held.** V10 and V8c were the delicate ones, and V8c stays partial.

### What changes with part 6

* **Untracked Python modules beside committed files are refused,** ignored ones too,
  because Python could import them. Commit them or move them away. A `.venv`,
  `.private`, caches, data and scripts of other kinds may stay.
* **`PYTHONPATH` keeps only folders of the trial commit.** Anything else has to be
  in the command, whose digest is in the entry.
* **Python starts more slowly,** because an adapter gets no cached bytecode. This was
  not measured with numpy or torch.
* **An adapter has to end everything it starts.** What still runs 10 seconds after a
  stage makes the run a loss, with `still_running` in its entry.
* **Ctrl-C ends the adapter** with all it started. Closing the terminal does not.
* **If something is refused as in progress** and nothing seems to run, something that
  an adapter started still does. `ps -axo command | grep keeper` shows a line that
  ends in `keeper 12345`, and `pgrep -lg 12345` lists what is left.
* **Put the adapter right behind its interpreter,** as in `python v09/adapter.py`.
  With `env`, `python -u`, a wrapper or a pyenv shim in front, `adapter` is empty in
  the entry, and the reviewer has to ask what ran.
* The new ledger appears with its first outcome. The evidence of a run needs a `.json`
  name, and no part of its path may be a link.
* To repeat an audit on the locked code, use `python3 ratchet/ratchet.py pairs - --out
  .private/recheck < W/pairs.json`, with `--checkpoint` and `--start-sha256` as for
  `v07.py`. A stray file beside the audit has no effect there.

### How to review part 6

It needs somebody who wrote no part of it, best a person or another model.

1. **Check that nothing older changed.** This prints nothing:

   ```sh
   git diff 9a43407 -- ratchet temporal_audit pulse experiments/next-lock/[1-5]-*.patch \
     experiments/next-lock/test_{series,review,fifth,part5_review}.py
   ```

   `Unchanged` in [test_sixth.py](test_sixth.py) pins the older patches and test files,
   and shows that of the ratchet's older tests only two changed, each in one value.
2. **Run it**, as [above](#run-it), and make the copy by hand.
3. **Read the patch in the copy** in this order, and try to break each promise:

   | Code | Promise |
   |---|---|
   | the first lines, `Locked`, `load_audit` | No code runs in the ratchet or its audit but the locked files and Python's library |
   | `store`, `linked`, `beside` | Nothing is written through a name that somebody else made. A report has one name and cannot hide |
   | `drift`, `files_of`, `committed`, `scrubbed` | What Python imports from the source is the trial commit. A file is named only if the command runs it |
   | `staged`, `pairs`, `audit_stage` | Nothing of the adapter is running when its rows are scored, and the entry names what was scored |
   | `whole`, `verify`, `advance_of`, `unproven` | `verify` passes only over what this ratchet could have written |

4. **Doubt these first.** They are choices, not proofs:
   * A process group stands for everything that an adapter started, and 10 seconds
     are enough for it to end.
   * Git decides whether a file differs from the commit, with the filters that the
     checkout has set.
   * A source is refused for a module that perhaps nobody imports.
   * A log of the audit without any report beside it is believed.
   * `NEEDED` in [test_sixth.py](test_sixth.py) lists the 74 protections. What is not
     in that list was not taken out.
5. **Decide.** If a trial can still be `eligible` on work that is not its own, or an
   attempt, a report or the ledger can be lost in a way not listed under [Residual
   issues](#residual-issues) or below, it needs another part. If not, the lock can
   be cut.

### Limits of part 6

* **An adapter that leaves its process group is not seen,** as with `setsid`, a
  daemon or a job for `launchd`. It keeps no claim, and it could still change files
  while they are scored. Nor are the claims safe if somebody kills the helper shell.
* **Code outside the commit can still run.** Only modules that Python finds beside
  committed files are refused. A committed script that calls an untracked one,
  packages in `.venv` and a wrapper in front can still be `eligible`.
* **V8c is closed in part.** Rehearsals under an old commit are noticed only while
  the reports that the audit wrote for them lie beside its log.
* **The ratchet trusts Git, the Python that runs it and its own file.** A filter set
  in the source, a `.pth` file in the Python environment or a changed `ratchet.py`
  can deceive it. `shasum -a 256 ratchet/ratchet.sha256` gives the lock id from
  outside. With `PYTHONPATH` set, start it with `python3 -I`: Python 3.9 loads some
  modules from there before the ratchet can object.
* **Harm on purpose was not tried** beyond these tests. On a volume that ignores
  owners, as external disks on a Mac often do, `.private/` is open to other users.
* The author is an agent, of the same model family as parts 2 to 5, and had read both
  reviews. The 21 tests came first, but the 32 new ones and the 14 neighbours come
  from the same hand as the code.
* One Mac and local APFS, with single runs on exFAT and HFS+. Linux, network drives
  and lost power are untested. All rows are invented.

### Verdict

**Part 6 is ready for an independent review. The lock is not ready to be cut.** The
patch does what was asked of it, and only its author has looked at it so far.

**Next decision,** for the owner:

1. **Who reviews part 6?** A person or another model. Only part 6 needs it. If the
   review breaks a promise, the lock waits again.
2. **Which check on labels goes into the same cut?** Recommended is the reference
   manifest of ce8ac16 with a plain repeat of the run. The other prototype has
   failed two reviews, see [where it stands](#labels-and-coverage). Coverage stays with
   the private review of each trial.

Until then approve nothing. Run one trial at a time, each with its own evidence path
and work directory.

## Part 7

### Design and criteria

Locked on 2026-12-29 on top of a1a47ac, before a line of the patch was written. This
text stays as it is, and results go below it. Read first: the [review of part
6](PART6_REVIEW_REPORT.md) and [its tests](test_part6_review.py), this page and the six
parts. Tried first: what the environment can do to Python, shells and Git on this Mac,
and probes beside the 19 defects. Sixteen neighbours turned up, listed as Q1 to Q16.

**Decision record**

* **Claim and gap.** With seven parts none of the 19 reproduced defects is left, and
  none of sixteen neighbours. Every older promise still holds. The gap: the review
  proposes fixes that nobody has tried, and for one defect, P3c, no change to the
  ratchet can be the whole fix.
* **Closest rival.** The fixes as the review words them: longer lists of variables, Git
  options and program names. As far as reading can tell, Q1 to Q9 get past those lists.
  A stronger rival is still to run an export of the commit in a sandbox. That needs a
  decision of the owner, because adapters read private data next to them.
* **Value.** Part 4 can look back over one ledger only, so whatever is found after the
  cut costs a third one. If part 7 holds, its review is the last step before the cut.
* **Decisive evidence.** The 27 tests of [test_part6_review.py](test_part6_review.py),
  not edited, on seven parts, together with all older suites. A single older test that
  has to be weakened, beyond the one value named below, would count against the patch.
* **Decision and bounds.** Write one patch, test it, record it, and stop. Invented rows
  in throwaway copies of 657ffef, one test process at a time and under 180 MB. The
  ratchet, audit, evidence and ledger of this tree are not touched. No trial, no
  approval, no lock.

**What becomes of the 19 defects**

| | With six parts | With part 7 |
|---|---|---|
| **P2** High | `PYTHONPATH=..` puts a folder outside the checkout before Python's library | A folder of `PYTHONPATH` stays only if it lies in the checkout, links followed, and holds a committed file |
| **P3a** High | `PYTHONUSERBASE` runs a file before a committed Python adapter | The environment of an adapter is built from a short list: who, where, language and number of threads. Nothing else gets through, and Python is told to skip the user's folder |
| **P3b** High | `BASH_ENV` runs a file before a committed shell adapter | The same list. zsh is sent where no startup file is. `PATH` is made anew: the folder of the program in the command and those of the system |
| **P3c** High | `sitecustomize.py` from `PYTHONPATH` runs in the ratchet before its first line | Closed for an isolated start and contained for any other, see [below](#p3c-cannot-be-closed-inside-ratchetpy) |
| **P4a** High | A rehearsal under an old commit is excused, because reports are looked for in the wrong folder | Each line that this ratchet has the audit log gets the id of its lock. Such a line is never an old candidate, whatever commit it cites and wherever its report is |
| **P6a** High, twice | `git replace` or `GIT_DIR` lets `verify --anchor` pass over a rewritten ledger | The ratchet follows the id of the commit down to the ledger itself and checks each hash on the way. Git gets the short list and an empty home, and only hands out objects. `verify` prints the commit it used |
| **P6b** High | A filter from `GIT_CONFIG_COUNT` hides an edited file | The ratchet hashes each file of the checkout itself and compares it with the commit. No index, filter or setting has a say |
| **P7a** High | `earlier_unproven: -5` excuses five candidates | These counts are whole numbers from 0, and no more unproven than found |
| **P4b** Medium | A copy of a public report excuses another rehearsal | As P4a. Among lines without a lock id, a report under an old commit that nobody recorded takes one candidate away |
| **P5** Medium | A compiled program borrows the name of a committed file | A file behind a program is named only if that program lies outside the checkout and is the Python that runs the ratchet, or the shell or Python that the `PATH` has under this name |
| **P6c** Medium | An untracked folder without `__init__.py` is imported | A folder with a module in it counts, at any depth |
| **P7b** Medium | `verify` passes over a review and an advance that `review` could not have written | `verify` builds both the way `review` does and compares the bytes. The reviewer has a name and the note a digest |
| **P8a, P8b** Medium | `ratchet/evidence` or `ratchet/trials` is a link that leads out | `verify` fails if one of them, a ledger or a folder above them is a link |
| **P7c** Low | An entry without `ratchet_lock` crashes the ratchet | Every kind of entry needs it. Any unexpected error is a refusal with exit 2, since 1 means `rejected` |
| **P7d** Low | `pairs - --out` crashes | `pairs` checks its arguments before it touches anything |
| **P8c** Low | A folder called `000.json` in `ratchet/trials` stops `verify` | Only plain files are read as manifests |
| **P8d** Low | The audit's folder is made before anybody looks where it is | The ratchet notes where its private folder is before the adapter starts, and makes nothing if that has changed |

**Neighbours, each seen on six parts**

| | Beside | What happens with six parts |
|---|---|---|
| Q1 | P3a | `HOME` leads to another user folder, whose `usercustomize.py` runs before a committed Python adapter |
| Q2 | P3b | An exported shell function, `SHELLOPTS` with `PS4`, or a `.zshenv` in `HOME` runs in a committed shell adapter |
| Q3 | P3b | A `cp` from a folder of the `PATH` runs in a committed shell adapter |
| Q4 | P6b | A filter in the `.git/config` of the source hides an edited file |
| Q5 | P6a, P6b | Git does not check the hash of what it reads. A tree or a ledger overwritten in `.git/objects` hides an edited file, or a rewritten ledger from `--anchor` |
| Q6 | P6c | A module that a submodule ignores is imported |
| Q7 | P6c | A committed link leads Python to a module outside the commit |
| Q8 | P4b | A decoy with the right name excuses a rehearsal that was scored with `v07.py` itself |
| Q9 | P5 | A compiled program called `sh` outside the source, or one that takes its first argument for something else, borrows the name of a committed file |
| Q10 | P7b | `verify` takes `0` for `false`, and a run record with fields that no ratchet writes |
| Q11 | P8a, P8b | The ledger itself is a link that leads out |
| Q12 | P8c | A pipe called `000.json` in `ratchet/trials` makes `verify` wait for ever |
| Q13 | P8d | An adapter puts a link in place of `.private` itself, and the audit's folder ends up in `ratchet/evidence` |
| Q14 | P7d, P8d | `pairs --out` with a tracked folder writes the private rows there before it refuses, and leaves the folder |
| Q15 | P7c, P7d | An error nobody expected exits with 1, which means `rejected` |
| Q16 | P3c | What code from `PYTHONPATH` changed inside Python is still changed when the ratchet judges, so an altered lock passes |

#### P3c cannot be closed inside `ratchet.py`

Python runs `sitecustomize` before it reads a line of the script it was given, so no
script can prevent it. Part 7 does two things:

* **A front door.** `./ratchet/ratchet.py`, or `python3 -I -S ratchet/ratchet.py`. Python
  then takes nothing from the environment and no file from its packages folder.
* **A second start.** Started in any other way, the ratchet first starts itself again like
  that, with the short list for an environment. Such code may run in the first process.
  It is gone before anything is read or judged.

The test of the review only looks whether the file ran. So it can pass through the front
door and never with a plain `python3 ratchet/ratchet.py`. Code written to deceive the
second start can still do that.

#### Where the design leaves the review's proposal

* It would strip a list of variables. The probes found others that do the same, so there
  is a list of what may pass instead.
* It would give each Git call more options. Q4 and Q5 deceive Git itself, whatever its
  options. So the ratchet compares content with hashes, and Git is no longer believed.
* It would search all folders for reports. A report proves nothing by lying there, as P4b
  shows. So the log says which lock scored a line, and reports only count for the rest.
* It would trust known program names outside the checkout. Q9 has such a name.

**Older tests that must change, and no others.** One of the 103 tests of the ratchet's
suite, `test_a_module_from_outside_the_commit_is_a_changed_source`, lists `data/json.py`
among the files that may lie in a source. Python can import it as `data.json`. That is
P6c. One value changes there.

**Part 7 passes only if all of this holds,** on Python 3.9.6, 3.12.16, 3.13.18 and
3.15.3, one after the other. 3.13.18 is no longer installed on this Mac. If a build of it
cannot be had in the scratch folder, the result says so and rests on the other three.

1. All 27 tests of `test_part6_review.py` pass on six parts as they are, so each of the 19
   defects is shown. The file builds and pins six parts, so on seven it is loaded with
   four values of its set-up changed and no line of a test. Then all 19 marked tests pass
   as ordinary ones, P3c through the front door. Seven of the eight others pass. The
   eighth compares the lock with that of six parts. It may fail over the new id only, and
   has to pass once it is told that id.
2. On seven parts, unchanged: the 24 tests of the second review, the 26 of the first, the
   21 checks, the 14 neighbours of part 6 and 16 of the 17 tests of part 5. The other one
   names the same two tests as with six parts. None skips.
3. `test_sixth.py` passes as it is.
4. 102 of the 103 tests of the ratchet's suite pass unchanged. The one named above changes
   in one value.
5. The 13 tests of `test_series.py` pass with the seventh part added to its list. Gates,
   thresholds, baseline and the seven recorded outcomes stay the same.
6. Q1 to Q16 are shown on six parts and gone on seven.
7. Each protection of part 7, taken out alone, makes the ratchet's own suite fail.
8. An adapter started [as v0.9 was](https://github.com/qxlsz/mirrxor/blob/fbaf8d7d4b7d3a40af4a1796f29c6a885aba928b/v09/README.md)
   is still `eligible`, with its file named.
9. `git diff a1a47ac` is empty for parts 1 to 6, all earlier tests, the plan and report of
   the review, `ratchet/`, `temporal_audit/` and `pulse/`. Nothing is active.

**Dropped** if another older test has to be weakened, if a gate, a threshold or a recorded
verdict changes, or if 1 to 6 need a change to the locked audit or a dependency. **Said
openly** where only a part of a defect can be closed.

**Predictions.** P3c is the least certain, for the reason above. P4b and P5 will stay
partial: a line that `v07.py` logged by itself is believed once its report is gone, and the
`PATH` is still believed about the program that the command names. A source whose files Git
changes on checkout, as with LFS, will be refused. The rest should pass.

**Not attempted:** labels, coverage, a sandbox, files outside the commit that a committed
file calls by their path, packages in `.venv`, adapters that leave their process group,
Linux, network drives and lost power.

### Results of part 7

Written after the patch. The text above was pushed first, as 8341225.

**All nine conditions hold, on all four versions of Python.** 3.13.18 came from its official
standalone build, checked against the published SHA-256 and deleted after the runs.

| Condition | With seven parts |
|---|---|
| 1. Third review | **19 of 19 defects are gone,** and no line of a test changed. 18 pass as the review starts the ratchet, P3c through the front door only. Seven of the eight other tests pass. The eighth fails over the new lock id alone and passes once it is told that id. On six parts all 27 pass, so each defect still shows there |
| 2. Older tests on seven parts | 24 of 24, 26 of 26, 21 of 21 and 14 of 14 pass unchanged, and so do 16 of the 17 of part 5. The other one names the same two tests as with six parts. None skips |
| 3. `test_sixth.py` | 12 of 12, as it is |
| 4. The ratchet's suite | 129 pass: 102 older tests unchanged, the one named above with one value changed, and 26 new ones |
| 5. The series | All 13 tests pass with the seventh part in the list. Gates, thresholds, baseline and the seven recorded outcomes are the same |
| 6. Neighbours | Q1 to Q16 are gone, and so are four more that turned up while writing |
| 7. Protections | **98 of 98** were noticed when they were taken out alone. So were the 55 of part 6 that are still in the code as they were |
| 8. As v0.9 | `eligible`, with its file named |
| 9. Nothing else | The diff against a1a47ac is empty for all that the condition names. Nothing is active |

| Tests, one process after the other | 3.9.6 | 3.12.16 | 3.13.18 | 3.15.3 |
|---|---:|---:|---:|---:|
| Third review, seven parts: started as there, and in the other way | 25 and 2 of 27 | 25 and 2 of 27 | 25 and 2 of 27 | 25 and 2 of 27 |
| Third review, six parts, as it is | 27 of 27 | 27 of 27 | 27 of 27 | 27 of 27 |
| Second review, seven parts | 24 of 24 | 24 of 24 | 24 of 24 | 24 of 24 |
| First review, seven parts | 26 of 26 | 26 of 26 | 26 of 26 | 26 of 26 |
| The 21 checks, seven parts | 21 of 21 | 21 of 21 | 21 of 21 | 21 of 21 |
| The ratchet's suite, seven parts | 129 of 129 | 129 of 129 | 129 of 129 | 129 of 129 |
| `test_series.py`, seven parts | 13 of 13 | 13 of 13 | 13 of 13 | 13 of 13 |
| `test_fifth.py`, seven parts | 16 of 17 | 16 of 17 | 16 of 17 | 16 of 17 |
| Neighbours of part 6, seven parts | 14 of 14 | 14 of 14 | 14 of 14 | 14 of 14 |
| Neighbours of part 7: shown on six parts, gone on seven | 25 and 25 | 25 and 25 | 25 and 25 | 25 and 25 |
| Protections of part 7 and of part 6 taken out and noticed | 98 and 55 | 98 and 55 | 98 and 55 | 98 and 55 |
| `test_sixth.py` on six parts, as it is | 12 of 12 | 12 of 12 | 12 of 12 | 12 of 12 |
| The 80 oldest tests on five parts, as they are | 80 of 80 | 80 of 80 | 80 of 80 | 80 of 80 |
| Time of `test_seventh.py` | 20 min 04 s | 19 min 08 s | 12 min 12 s | 11 min 57 s |
| Time of the 150 tests in a copy made by hand | 3 min 20 s | 1 min 29 s | 1 min 31 s | 2 min 07 s |
| Largest process | 52 MB | 59 MB | 59 MB | 79 MB |

The neighbours of part 7 are 25 tests for 20 of them, since some have two or three forms.

Also seen, on 3.12.16:

* On 120 random states of a checkout the ratchet and `git status` agreed each time, 64 clean
  and 56 changed.
* On 602 random states of a source, part 7 refused all that part 6 refused, apart from five with
  untracked data in a submodule, and ten more.
* A Git that lied about the commit, its files and its settings got the source refused and could not
  pass off another file.
* A source with 3,000 files and 20,000 more beside them was compared in about 0.2 s.
* With `DYLD_INSERT_LIBRARIES` set, the library was in the first Python only. The second one,
  the adapter, Git and the audit started without it.

**What differs from the locked text**

* **The locked design had a hole of its own.** It put the folder of the adapter's program on its
  `PATH`. For a committed script that is started by its path this is the source, where an untracked
  file called `cp` would have run in it. Six parts do not have this. Now the `PATH` holds the
  folders of the system and nothing else, and a test keeps it so.
* Four more neighbours are closed. `pairs --out W < W/pairs.json` deleted the rows that it was
  given (Q17). A source that is a partial clone made Git start a program that its own settings
  name (Q18). A pipe in the place of the audit's log let a run wait for ever, and no entry said
  so (Q19). For an adapter that asks for `git status`, as that of v0.9 did, Git started a program
  that the settings in `HOME` name (Q20).
* An error that nobody expected is a refusal only until the adapter has trained. After that it
  is a recorded loss, so that no attempt is lost.
* No link is followed below `.private/`, whether it was there before the run or not.
* At first 4 of 82 protections could be taken out unnoticed. Their tests were too weak and are
  sharper now. A few guards proved superfluous and are gone. Two of the 55 protections of part 6
  are no longer noticed by the tests that part 6 names for them, and have sharper ones now. A crash
  over a malformed note is a refusal as well. And an adapter does not hear of the folder that the
  older test names for cached bytecode, which only Python 3.9.6 showed.
* A comparison with part 6, function by function, showed two checks that the first draft had lost:
  a changed executable bit, and old candidates without a report beside others that have one. Both
  are back. One thing is still milder on purpose. Untracked data in a submodule is no reason to
  refuse, as it is none in the source itself.

**The predictions held.** P3c is closed through the front door only. P4b and P5 are partial, see
the [limits](#limits-of-part-7). A source with other line endings than its commit is refused.

### What changes with part 7

* **Start it through its front door:** `./ratchet/ratchet.py lock`, or `python3 -I -S
  ratchet/ratchet.py lock`. The plain `python3 ratchet/ratchet.py` still works. It starts Python
  twice, which takes about 20 ms.
* **An adapter finds a short list of variables:** `HOME`, `USER`, `LOGNAME`, `TMPDIR`, `TZ`, `LANG`,
  `LC_*`, `XDG_CACHE_HOME`, those that end in `_THREADS`, and what the contract sets. All else belongs
  in its commit or in its command, whose digest is in the entry. That goes for `PYTHONHASHSEED`
  and `PYTORCH_*` too.
* **Its `PATH` holds the folders of the system only.** Name other programs by their path, and
  Python as `sys.executable`. A shell adapter gets its Python as an argument.
* **Python, zsh and Git read nothing in `HOME` for it.** Packages from `pip install --user` are not
  found, so use a `.venv`.
* **The source has to be the commit byte for byte.** One with LFS, other line endings or `$Id$` is
  refused. So is one that Git only reads with a `safe.directory` in your settings, since those are
  not read.
* **Untracked folders with Python files are refused** if their names could be packages, such as
  `data/convert.py`. Move them away, or into a folder with a dot or hyphen in its name.
* **`.private/` may be a link that leads out of the repository.** Below it no link is followed.
* **`verify --anchor` prints the commit that it used.** Give the whole id, since a short one can be
  the name of a tag.
* `adapter` is empty in the entry for a Python that was copied into the source, or a shell that is
  not the one on the `PATH`. The reviewer then has to ask what ran, as with part 6.

### How to review part 7

It needs somebody who wrote no part of it, best a person or another model.

1. **Check that nothing older changed.** This prints nothing:

   ```sh
   git diff a1a47ac -- ratchet temporal_audit pulse experiments/next-lock/[1-6]-*.patch \
     experiments/next-lock/test_{series,review,fifth,part5_review,sixth,part6_review}.py \
     experiments/next-lock/PART6_REVIEW_{PLAN,REPORT}.md
   ```

   `Unchanged` in [test_seventh.py](test_seventh.py) pins them as well, and shows that of the
   ratchet's older tests only one changed, in one value.
2. **Run it**, as [above](#run-it), and make the copy by hand.
3. **Read the patch in the copy** in this order, and try to break each promise:

   | Code | Promise |
   |---|---|
   | the first lines, `bare` | Nothing from the environment runs or decides when the ratchet judges, or in what it starts |
   | `git`, `objects`, `tree`, `same`, `drift`, `at_revision` | What a commit holds is decided by its hash and not by Git. What Python imports from the source is in the commit |
   | `program_of`, `committed`, `scrubbed` | The program that was looked at is the one that starts, and the entry names a file only if it ran |
   | `pairs`, `closed_among`, `unproven` | A candidate that this ratchet scored is recorded, or `verify` fails |
   | `home_of`, `audit_stage`, `bytes_of`, `main` | Nothing private goes where a link leads, nobody waits for ever, and no error looks like a verdict |
   | `whole`, `plain`, `review_of`, `verify` | `verify` passes only over bytes that this ratchet could have written |

4. **Doubt these first.** They are choices, not proofs:
   * `HOME`, `TMPDIR` and `XDG_CACHE_HOME` get through, because adapters find models and caches there.
   * The `PATH` is believed about the first word of a command, and about where Git is. A false Git
     can refuse a source, but it cannot change what a commit holds.
   * Content is compared with SHA-1, as Git does, but without Git's check for known collisions.
   * Untracked data and scripts may lie in a source, in its submodules too.
   * `NEEDED` in [test_seventh.py](test_seventh.py) lists the 98 protections. What is not in that list
     was not taken out.
5. **Decide.** If a trial can still be `eligible` on work that is not its own, or an attempt, a
   report or the ledger can be lost or changed in a way not listed under [Residual
   issues](#residual-issues) or below, it needs another part. If not, the lock can be cut.

### Limits of part 7

* **With a plain start, code from the environment still runs once,** before the ratchet starts
  again. Code that is written to deceive the second start can do so. Use the front door.
* **Code outside the commit can still run in an adapter:** packages in `.venv`, files that a
  committed file calls by their path, programs that Git starts for the adapter because the
  `.git/config` of the source says so, and what programs other than Python, zsh and Git find in
  `HOME`.
* **The `PATH` is believed about the program that the command names.** A false `python3` in a folder
  at its front would run, and the entry would name the committed file behind it.
* **P4b is closed in part.** A line that `v07.py` logged by itself, under an old commit, is believed
  once its report is gone. What this ratchet scored is not, with or without a report.
* **Whoever edits `.private/` or writes a ledger line by hand is not noticed.** Only Git history and
  `--anchor` show the second.
* A folder of data with a plain name, such as `data/`, is searched for modules three times in each
  run. Keep large ones in `.private/`.
* The author is an agent, of the same model family as parts 2 to 6, and had read the review first.
  Its 19 tests came first, but the 26 new ones and the neighbours come from the same hand as the
  code. That hand also wrote the hole named above, and found it by reading and not by a test.
* One Mac and one external APFS disk. Linux, network drives, other file systems and lost power are
  untested. All rows are invented.

### Verdict on part 7

**Part 7 is ready for an independent review. The lock is not ready to be cut.** Three reviews in a
row found what the author of a part had missed, so its own tests are not enough.

**Next decision,** for the owner:

1. **Who reviews part 7?** A person or another model. Only part 7 needs it.
2. **Which check on labels goes into the same cut?** Recommended is still the reference manifest of
   ce8ac16 with a plain repeat of the run, as [above](#labels-and-coverage). The third review would
   add controls with smoothed and shuffled noise. They need a decision and a review of their own.
3. **Is a sandbox worth it?** Most of what is left under [Limits](#limits-of-part-7) is code outside
   the commit. Only running an export of the commit, with its packages and data named, would end it.

Until then approve nothing. Run one trial at a time, each with its own evidence path and work
directory.
