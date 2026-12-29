# The next ratchet lock, for review

The complete patch for the next [ratchet](../../ratchet/README.md) lock, in
four files that apply in order to 657ffef. It needs a review by someone other
than its author.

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

## Run it

```sh
python3 -m unittest discover -s experiments/next-lock
```

13 tests in 10 to 15 seconds, run on Python 3.9.6, 3.12.16, 3.13.18 and
3.15.3 on one Mac. They build the copies, compare the code after each part
with a pinned SHA-256, run all 21 checks of
[test_next_lock.py](../../ratchet/test_next_lock.py) and the ratchet's own
suite on the result, and confirm that this tree is not activated.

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

  The first review covers part 1. Parts 2 to 4 have had no independent review.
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
   the id of that lock. If the old file changes, every mode refuses.
3. Once pushed, `verify --anchor <commit>` checks each ledger against Git,
   the old one with the old ratchet and the new one with the new.

A trial id of the old ledger cannot be used again, and neither can a report
recorded there be recorded by hand. Its six candidates still count as earlier
candidates. Its outcomes are not carried over as new results.

## Cutting the lock

Not done here, only rehearsed in a disposable clone with an invented baseline
report. For the owner, after an independent review:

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

**`eligible` is still not enough to approve a candidate.** With all four
parts, each of these was `eligible` on invented rows:

* A witnessed run that withholds every reading of 8 of 28 people and reads
  others instead.
* A witnessed run whose exporter rewrote the labels, with a constant guess of
  77 BPM and 456 of 672 readings within 5 BPM.
* An adapter that only copies files made earlier. The ratchet witnesses the
  order of the files, not how they were made.
* A ledger line written by hand with a made-up `run`. `verify` passes it.
  Only Git history shows it.

The first two need another audit lock. For the others the reviewer has to
read the adapter at the trial commit and use `--anchor`.

Also open:

* A run that is killed leaves no entry by itself. `verify` notices only when
  the audit had already logged the scoring.
* `append` does not check for a short write, so a full disk could cut a
  ledger line. This is from reading the code and has not been tested.
* Part 2 needs symbolic links. A third ledger would need part 4 to look back
  over two.
* The checks and parts 2 to 4 have the same author.
