# Can the ratchet be fooled?

MirrXor sprint 01, trial 9 of 200. The [ratchet](../../ratchet/README.md) at
commit 96296fe, lock `9a56a409…`, was given invented trials with invalid
records, missing rows, duplicate attempts and selective coverage. No private
rows, weights, replay or holdout were read. The locked ratchet is unchanged.

**Its rejections held. Its `eligible` is not yet enough to approve a
candidate.**

* All 50 row defects ended in a refusal or a rejection: 33 invalid values,
  8 kinds of missing row, 5 kinds of doubled row and 4 kinds of selective
  coverage.
* Nine other kinds of defect still end in `eligible`, or in a ledger that
  passes `verify`. [proposed.patch](proposed.patch) closes all nine in a
  throwaway copy. It has not been applied.
* Selective coverage that keeps the counts level passes every gate, with
  the patch or without it.
* The six tracked outcomes are not affected. The patched copy gives each
  the same verdict and failed gates, and finds no damage in the ledger.

## Run it

From the repository root, with Python 3.9 or later and git:

```sh
python3 -m unittest discover -s experiments/freeze
```

25 tests, about 20 seconds, run on Python 3.9.6, 3.12.16 and 3.13.18. Each
gap test checks today's answer next to the patched copy's answer, so **a
passing suite means the gaps are still open**.

## Decisive test

A trial that loses must not become `eligible` through the ratchet's own
witnessed `run`. It can.

`test_decisive_a_crashed_audit_is_recorded_with_an_earlier_report` runs two
trials from one commit with the same checkpoint bytes. The first is a valid
candidate that gains six readings. The second is a copy of v0.4, which gains
nothing, plus one number too large for a float. The audit crashes on that
number. The ratchet still records the second trial as `eligible`, with all
15 gates passing on a byte copy of the first trial's report. `verify`
passes, and an approval makes the second trial the baseline.

The cause is in `audit_stage` (`ratchet/ratchet.py:704`). A crash exits 1,
the same code as a scored loss. The ratchet then looks for the report by
checkpoint digest and finds the earlier one. A damaged private receipts log
has the same effect on ordinary rows. This needs a rerun with identical
checkpoints and a crash, so it should be rare, but no gate shows it.

## Closest baseline

The ratchet's own 42 tests, which all pass while every gap below is open.
They cover missing report fields, malformed counts, disagreeing runs,
repeated ids and edited chains. None feeds in a missing, doubled or
malformed row, and none runs `verify --anchor`. With the audit's 42–180 BPM
range check switched off, those 42 and the audit's own 107 still pass, and
this suite fails.

## Gaps the patch closes

In the order of the `Open` tests.

| Defect | Kind | Today | Patched copy |
|---|---|---|---|
| The audit crashes on a rerun and the earlier trial's report is used | invalid, duplicate | `eligible` | `rejected` |
| A report that `adopt` rejected is recorded by hand under a new id | duplicate | `eligible` | `refused` |
| A worse run in the same evidence file is left off the manifest | selective | `eligible` | `rejected` |
| One run is listed twice and counts as two that agree | duplicate | `eligible` | `rejected` |
| A report contradicts itself, such as every attempt in one fold, or verdict `fail` over passing checks | invalid, missing | `eligible` | `rejected` |
| A repeated JSON name hides a value, such as `holdout_eligible: true` in a report or `decision: reject` in a review | invalid | `eligible`, or approved | `rejected` or `refused` |
| A candidate is versioned `v0.4`. Its approval moves the baseline from v0.4 to v0.4, and later trials are not stopped | duplicate | `eligible` | `rejected` |
| The ledger lost its last outcome, holds one twice, or has one rewritten under another lock id | missing, duplicate | `verify` passes | `fail` or `incomplete` |
| The audit scored three candidates that nobody recorded | missing, selective | `verify` passes | `fail` |

`verify --anchor <commit>` already shows a shortened or rewritten ledger.
That now has a test.

## Gaps that need more than the patch

| What gets through | Today | What would settle it |
|---|---|---|
| **8 of 28 people lose every accurate reading** while others gain as many | `eligible`, audit `pass`, no warning | An audit check on people who lose every accurate reading, `silenced` in the tests |
| The exporter rewrites labels, structural flags or v0.4 readings. A constant guess of 77 BPM then puts 456 of 672 attempts within 5 BPM, against 145 for v0.4 | `eligible` | One digest of those columns in the audit lock, `reference` in the tests |
| A report that no run produced is recorded by hand and approved | becomes the baseline | A decision: approve witnessed runs only |
| A run is killed after its outputs exist | no ledger entry | A decision: write an entry before the run starts |
| A gain of one reading after any number of recorded losses | `eligible` | A decision: ask for a larger gain as attempts add up |
| Two branches each record a trial | the joined ledger is refused | Record trials in one place |

## Limitations

* The rows are invented, and v0.4's readings are spread over people
  arbitrarily. The 8 of 28 shows that no gate looks at people. It does not
  estimate how often that happens. The trade itself is real: on originals
  the tracked v0.7 went from 95 to 98 accurate readings while losing 19 of
  v0.4's 95.
* Most row defects go straight to the audit. Four run end to end through an
  adapter.
* The list is not complete. A hand edit that keeps every count consistent
  passes the patched copy too.
* The patch sees unrecorded scorings only through the audit's private
  receipts, which start empty in each worktree. The tracked v0.9 report
  counts no earlier candidate, while the ledger counts four.
* The patch is tested here and has had no independent review.

## Recommendation

1. **Keep the ratchet locked for this sprint** and keep using it to reject.
2. **Do not approve an `eligible` outcome on its word.** Check by hand that
   the entry has a `run` with `witnessed: true`, its evidence digest is in
   no earlier entry, the manifest lists every run of the evidence file, and
   `verify --anchor` passes against a pushed commit. Then read `lost_good`
   per encode in the scorecard, and the people behind it in the private
   report.
3. **Apply the patch with the next audit lock, not before.** Any edit to
   `ratchet.py` changes the lock id. `verify` then recomputes none of the
   six outcomes and, unpatched, still says `pass`. A new audit lock needs a
   new ledger anyway. At that point run `git apply
   experiments/freeze/proposed.patch`, then `sh ratchet/relock.sh`, and move
   the `Open` tests into `ratchet/test_ratchet.py` with the patched answers.
4. **Add three things to that audit lock:** the check on silenced people,
   the digest of the reference columns, and a refusal instead of a crash
   for numbers too large for a float. Set the limit on silenced people
   before the next candidate has outputs.

The three rows marked "a decision" are the owner's call. The first matters
most: a directory scored with `adopt` is never eligible, yet a report typed
by hand can be. Requiring a witnessed run at approval changes one existing
test.

## Sources

* Abstaining can raise average accuracy and still widen the gap between
  groups: [Jones et al. 2021](https://arxiv.org/abs/2010.14134).
* Repeated scoring on the same data invites overfitting. The Ladder accepts
  a new best only when it wins by a margin:
  [Blum and Hardt 2015](https://arxiv.org/abs/1502.04585), section 3.
* Receivers disagree on repeated JSON names:
  [RFC 8259, section 4](https://www.rfc-editor.org/rfc/rfc8259#section-4).
  I-JSON forbids them:
  [RFC 7493, section 2.3](https://www.rfc-editor.org/rfc/rfc7493#section-2.3).
  Python [keeps the last one](https://docs.python.org/3/library/json.html#repeated-names-within-an-object).
* A log is shown to be append-only against a hash published earlier, as
  `--anchor` does:
  [RFC 9162, section 2.1.4](https://www.rfc-editor.org/rfc/rfc9162#section-2.1.4).
