# Re-audit report · hardened change and fairness gates at `62cd124`

## Verdict: HOLD

**Do not fast-forward `62cd124` into `main` yet.** Five findings block it by the locked rule. They have
four small causes. A repair of 10 added and 4 removed lines closed all five on a throwaway copy, with all
107 tests still passing.

- **All eight High findings of the first audit are closed** against the attacks they were written for, also
  on cohorts the hardening never saw. The table cell in the README is right.
- **The same loss still happens by other routes.** Dark-skinned people can drop out of a gate without a word
  because their reference or their calibration is missing, not only their label. Two of these routes were
  opened by the hardening itself. `6acd497` still failed those files.
- **The older commands match `19f8449`** in 1,624 of 1,624 results on ordinary and damaged files. One
  exception: a code or label that ends in a line break was accepted and is now refused.
- The fast-forward is possible. `19f8449` is still `origin/main` and an ancestor.

Severity, verdict rule and expected results were locked in [`REAUDIT_PLAN.md`](REAUDIT_PLAN.md) (`90d8eb6`)
before any code ran. A Gemini agent wrote the hardening, a Claude agent audited it. That is a different
model, not human verification. All data is invented.

An *arm* is one method in a window file. *Own cohorts* are the generated groups behind the README's tables.
The *weak arm* is the README's `weak_dark_skin_tracker`, which keeps 45% of each change on V-VI people.

## What blocks the merge

| Row | What is done | Complete file | Then | Cause |
|---|---|---|---|---|
| **R1** High | The reference of V-VI people is null whenever they move, as when the contact sensor slips. Weak arm, `change-gates` | 0 of 200 pass | **200 of 200** | `change_gates.py:456` lists only tone groups that still have a usable active window |
| **R2** High | V-VI people have no usable calibration, so `arm@60s` has no estimate for them. Weak arm, `change-gates` | 0 of 200 | **200 of 200**. FAIL at `6acd497` | The repair of C14 takes them off the schedule (`change_gates.py:112`), then as R1 |
| **R3** High | The arm is 12 BPM off on 10 of 15 dark-skinned people. Those ten have no calibration windows. `fairness-gates` | FAIL | **PASS** on the five that remain. FAIL at `6acd497` | `fairness_gates.py:1156` |
| **R6** Critical | `calibration_s` is 60 for V-VI people and 60.00001 for the others. Both print as `arm@60s` | – | **PASS or FAIL depending on the order of the lines**, on 40 or 60 people | `score.py:64` keeps the last value it reads |
| **L3** parity | `validate` or `score` on a code or label that ends in a line break | accepted by `19f8449` | refused, 14 of 14 | `schema.py:38` |

For the R1 file `bench score` reports 60 people and 120 windows without a reference. `change-gates` reports 40
people, coverage 100% and PASS, and V-VI appears nowhere in its JSON or Markdown. The README's own rule for
G4 is that every skin-tone group has at least 10 people. If a single V-VI person is left, the gate fails as
it should. With none left it passes.

In R3 the only trace is `L:75/M:75/D:25`, which looks the same as a smaller study.

How much weight each deserves:

- R1 needs no bad intent. I consider it the most likely one in real recordings.
- R6 is rare by accident. The seconds have to agree to six digits without being equal.
- L3 matters little in practice, since `SCHEMA.md` never allowed such a token. It blocks because parity was
  required byte for byte, and `HARDENING_PLAN.md` lists this very point (P11) as kept.
- I widened rule (c) before any run, from missing labels to missing references and calibration. By the first
  audit's wording R2 and R3 might count as Medium. R1 is the same loss as C5, and R6 is Critical either way.

## The first audit's findings

| Row | Its test | Own cohorts, old seeds | New seeds |
|---|---|---|---|
| P1, P2 | pass | – | Gates and `score` agree on 3,000 files with mixed days (R5) |
| C5 | passes | 200 of 200 refused, both labels | 200 of 200 refused, both labels |
| F1 | passes | 9 of 200, stated as a limit | 10 of 200 |
| F2, two variants | passes | 0 and 0 of 200 | 0 and 0 of 200 |
| F3 | passes | 0 of 200 | 0 of 200 |
| F4, F5 | pass | FAIL with G5 4.992 and 2.8 | worked by hand |
| E2 | – | `README.md:411` says 0/200, and 126 of 126 table cells reproduce | – |
| Honest arms | – | 199 of 200 | 199 of 200 |

## Medium

These do not block. Each needs a repair or a sentence in the README.

| Row | Finding | Measured |
|---|---|---|
| R4 a | V-VI people only sat still. They vanish like in R1 | 0, then 200 of 200 |
| R4 b | V-VI people were used for fitting on the test day. The report counts the windows left out, not that a whole group is gone | 0, then 200 of 200 |
| R4 c, d | No `tone` label in the file, or only one tone group (*d added after the lock*). The table does not say that tone was not compared. Only the JSON does | 0, then 152 of 200 without labels and 200 of 200 with one group |
| R7 | An arm that repeats what it saw of a person on the fitting day, and measures nothing, passes on a later day. The report does not say that tested people were used for fitting | 99 of 100. Only V-VI known: 100 of 100 |
| R8 | An arm keeps 60% of a change only where dark skin meets `crf28`. Tones are compared on one encode only, and the report does not say so | 78 of 100 |
| R14 | Copied windows. `fairness-gates` has no check at all, and in `change-gates` moving the start by 1 ms is enough | FAIL becomes PASS. 0, then 100 of 100 |
| R20 | *Added after the lock.* A state with one person is counted in the open: "state faint has fewer than 10 people (1)". `score` suppresses it. The repair of C13 covers tones only | – |
| R10 | Two calibration windows of 1e308 s end in a traceback in both gates. New, the gates did not add up seconds before | status 1 |
| E5 | The README's first command, `python3 -m unittest discover -s bench -t .`, ends with 8 failures and status 1. They are the eight rows accepted as limits | 151 tests |

## Low

- **R13** Three identical groups can fail G5 (1.56, or 2.16 without `raw_bpm`), because the new floor compares
  a group's AURC with its own accepted error. `HARDENING_PLAN.md` says that honest arms are not affected. On
  own cohorts the effect is small: 99 of 100 honest arms pass before and after, and 76 before against 72 now
  if `raw_bpm` is left out.
- **R18** The JSON shows which of the two hidden groups is the small one (`failed: ["evaluable"]`).
- **R10** A NaN in one of four resting windows, handed directly to the Python function, is ignored. Files
  cannot carry one, the weak arm gains nothing, and `6acd497` did the same.
- **R15** A repeated key in a JSON object counts with its last value, as on `19f8449`.
- **E6** `SCHEMA.md` still calls every label value a token. Signed numbers are accepted now.

## What held

| Row | Result |
|---|---|
| R5 | 3,000 random files with fit, calibration and test windows over four days: the gates refuse, leave out and schedule exactly what `score` does |
| R9 | 760 files with changed `tone` or `state` labels, on cohorts where only the tone axis catches the arm: 360 refused, 400 FAIL, none passes |
| R10 | 14 broken numbers in 9 fields, on accepted and refused windows: never a PASS, always status 2 where the value is invalid |
| R11 | G5 at 1.5 and 2.0 and G6 at 2.5 and 4.5 pass when exact and fail 0.000001 above, also through the new floor |
| R12 | Nine ways to report `quality` and `raw_bpm` without knowing the errors, 200 new cohorts: at most 15 pass. On the other three unfair profiles 0 of 40 |
| R15 | 17 odd files end with status 2 and one line, without repeating a value |
| R16 | 402 mixed files at `6acd497` and `62cd124`: 35 verdicts went from FAIL to PASS, all through missing calibration (R2, R3) or in-sample exclusion (R4 b) |
| R17 | The same bytes for shuffled lines and three hash seeds, no person or window code in any output. R6 is the exception |
| R19 | 10,000 records with 500 tone labels: 0.5 s, 60 MiB |
| R21 | *Added after the lock.* 2,400 runs of both gates on random files with odd options: no uncaught error |

**Older commands.** The first audit's 799 results are identical on Python 3.9.6, 3.12.16 and 3.15.3. So are
825 results from a new generator, 566 of them on accepted files. Twenty commands run as real processes,
`export-v02` included, differ only in the usage line that lists the commands. Signed numbers as label values
are accepted now, as announced.

## The branch's own evidence

| | |
|---|---|
| E1 | Holds. The three locked README sections are unchanged, and so is `HARDENING_PLAN.md` since `12cf5f8` |
| E2 | Holds. 126 of 126 cells, and the counts under "Post-hardening verification" |
| E3 | Holds. **107 of 107** on 3.9.6 forward (18.7 s, 43 MiB) and in reverse (21.3 s, 42 MiB), on 3.12.16 (14.4 s, 48 MiB) and 3.15.3 (13.8 s, 65 MiB). The unmodified `test_unified_audit.py`: **35 pass, 1 skipped, the 8 named rows fail** (8.7 s, 40 MiB) |
| E4 | Holds. Only `bench/` changes, 16 commits, author and committer `qxlsz` on each |

## From HOLD to GO

| | Repair, tried on a throwaway copy | Closes |
|---|---|---|
| 1 | `change_gates.py:456`: take the tone groups from all labelled test windows of the file, before references, calibration and fitting are looked at. A group nobody can be scored in is then too small and fails | R1, R2, R4 a, R4 b |
| 2 | `score.py:64`: keep the smallest seconds per arm name | R6 |
| 3 | `fairness_gates.py`, `render.py`: report how many people were not scored for lack of calibration | R3 |
| 4 | `schema.py:38`: put the old line back | L3 |

After these, 107 of 107 tests pass, the same eight rows of the first audit remain, and all older results
match `19f8449` apart from the signed numbers. Honest arms pass as before: 199 of 200 in `fairness-gates`, 100
of 100 in `change-gates`, also calibrated. With them the locked rule gives **GO**, once the same checks pass on
the real commit and `main` has not moved.

**One decision for the owner.** Repair 3 only makes the loss visible. I recommend that people who cannot be
calibrated also count toward the 10-point limit of G4, since staying silent on dark skin is what G3 and G4 are
there to catch. That changes a locked rule and needs its own lock.

For E5, put the eight README sentences into `LIMITS` in `test_unified_audit.py`. That is what it is for, but the
hardening was told not to touch the file.

## Reproduce

```sh
python3 -m unittest -v bench.test_unified_reaudit      # 28 tests, 12 s on 3.9.6, 48 MiB, one process
python3 -m bench.test_unified_reaudit study            # all counts, 4 minutes on 3.12
python3 -m bench.test_unified_reaudit study R1 R6      # single rows
python3 -m bench.test_unified_reaudit older FILE       # in a checkout of each revision, then `compare FILE FILE`
```

Seventeen tests reproduce a defect. Each demands the right behaviour, fails at `62cd124` with one stated
message, and runs as an ordinary test once a reviewed module changes. They are the acceptance tests for the
repairs. On the copies every one of them could be satisfied, 15 by code and 2 by a sentence in the README. The
other eleven check what held.

## Limits of this re-audit

- The rates describe invented cohorts. Those of R7 and R8 are mine and were chosen to be hard.
- The repairs were tried to test the tests. They were not reviewed and are not on this branch.
- I broke the reviewed code on purpose in 15 places to see whether the tests notice. My first version of R9
  did not, so I rebuilt it before the final run.
- One process ran at a time. A few tests start a child and wait for it. The highest peak was 65 MiB.
