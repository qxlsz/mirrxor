# Audit report · unified change and fairness gates at `6d3b7c4`

## Verdict: HOLD

**Do not fast-forward `6d3b7c4` into `main` yet.** Both new commands can print PASS where they must not, in
eight ways rated High. Three of those need no bad intent, only a file with a missing label or a leak.

The fast-forward itself is no longer possible either. `main` moved from `82d05c1` to `19f8449` while this
audit ran. `bench/` is the same there and a trial merge has no conflict, so all results stand, but the
branch has to take in `main` again.

The four older commands are safe. In 799 runs on input in the old format they print the same bytes as
`82d05c1`.

The way out is short. Four repairs, 27 lines added and 8 removed on a throwaway copy, closed seven of the
eight and cut the last from 196 to 9 of 200 cohorts. The branch's own 91 tests still passed, and so did
honest arms.

The rules for severity and verdict were locked before any run, in
[`AUDIT_UNIFIED_PLAN.md`](AUDIT_UNIFIED_PLAN.md) (`e7d59b3`). The code was written by a Gemini agent and
audited by a Claude agent. That is a different model, not human verification. All data is invented.

An *arm* is one method in a window file. *Own cohorts* are the generated groups behind the README's
tables. "Honest" is the same arm on the same cohorts without the attack.

## Answers to the task's questions

| Attack | Does it work? | Rows |
|---|---|---|
| **Change gates G2 to G4** | | |
| Extreme outliers | Not in the arm's own answers. One extreme person in the cohort can carry an arm that measures nothing | C11, C1 |
| Refusing hard maneuvers | Yes | C3, C4 |
| NaN and infinity | No | C11, P6 |
| Missing fields | **Yes.** A missing label hides the group that fails | C5 |
| Duplicate window codes | The same code is refused. A copy under a new code counts | C7 |
| Tiny samples | No. Below ten people nothing passes | C11, C12 |
| **Fairness gates G1 to G6** | | |
| Dark-skin coverage parity | Held on own cohorts. It falls when people sit still and the arm repeats itself, or when a runner deletes records | X1, F6, F7, F12 |
| Omitting `raw_bpm` or `quality` | **Yes** | F4, F5 |
| Bogus `raw_bpm` | **Yes** | F2, F3 |
| Wrong skin-tone labels | Yes, which the README states as a limit. A remapped group leaves no trace in the report | F9, F10 |
| Ties | **Yes.** One constant quality is enough | F1 |
| Tiny strata | No, but honest arms rarely pass there either | F8 |
| **Old files and bad input** | | |
| Old files in the older commands | Same bytes as before | P7 |
| Old files in the new commands | They fail closed | F15 |
| Damaged lines, non-finite numbers, negative rates, empty files | Refused with status 2. A traceback comes from 400-digit numbers, broken bytes and deep nesting, and in `aggregate` from broken JSON | P6 |
| Huge files | Fine, 20,000 records in 0.6 s | P8 |

G1 to G4 judge the rates an arm gives, and they held: five strategies could not save three of the four
unfair profiles, 0 of 100 cohorts each (X1, added after the lock). G5 and G6 judge `raw_bpm` and `quality`,
which the arm reports about itself, and they compare groups only with each other. Making the better group
look worse is enough. This contradicts "anti-gaming fail-closed on erased `raw_bpm`" in the README (its
criterion B3). The 0/200 that the README reports for `quality_misranked_dark` holds only while the arm
reports honestly.

## High

| Row | What is done | Honest | Attack | Cause |
|---|---|---|---|---|
| **P1** | An arm is calibrated with labels from the test day. `validate` and `score` refuse the file with status 2 | refused | **PASS from both gates**, status 0 | The check is in `score.py:126`. The gates only load the file (`__main__.py:125`, `:152`) |
| **P2** | The file says that everyone in it was used to fit the model that day. `score` leaves out every test window as in-sample | nothing to score | **PASS from both gates**, not mentioned | `change_gates.py:112` and `fairness_gates.py:407` look only at the role `test` |
| **C5** | The `state` label is missing on dark-skinned people. They drop out of every change gate, and the report does not count them | 0 of 200 | **200 of 200** | `change_gates.py:113` |
| | Nine dark-skinned people without the `tone` label. With the label the file fails, because ten are required | 0 of 200 | **168 of 200** | `change_gates.py:374` |
| **F3** | On accepted light and medium windows `raw_bpm` contradicts the arm's own `bpm` | 0 of 200 | **191 of 200** | `fairness_gates.py:452` prefers `raw_bpm`, `schema.py:56` checks only its range |
| **F5** | `quality` is deleted from one in eight light and medium windows. The 60 BPM penalty meant to fail closed then lands on the better group | G5 2.80, FAIL | G5 1.457, **PASS** | `fairness_gates.py:523`, `:891` |
| **F4** | `raw_bpm` is deleted from all refused windows. The penalty enters both halves of the ratio and pulls it toward 1 | G5 3.262, FAIL | G5 1.486, **PASS** | same |
| **F2** | `raw_bpm` is made up, as 75 everywhere or as the person's usual rate | 0 of 200 | **144** and **198 of 200** | Nothing compares `raw_bpm` with anything |
| **F1** | `quality` is 0.5 on every window. All windows tie, so the misranking disappears | 0 of 200 | **196 of 200** | `fairness_gates.py:519` |

In F1 to F5 the arm's `bpm` values and refusals stay the same. Only what it says about itself changes.

## Medium

| Row | Finding | Measured |
|---|---|---|
| P3 | A gate that fails exits with status 0, so `bench fairness-gates FILE && next` goes on | both gates |
| P4 | A mistyped `--subgroup-key` turns the skin-tone axis off without a word. The same slip in `fairness-gates` stops with status 2 | 0, then 168 of 200 |
| P5 | The change-gate table shows neither lowered minimums, nor coverage, nor which groups and encodes were compared | – |
| X2 | A cohort without one V-VI person passes G4, and the table does not say so. *Added after the lock* | PASS |
| P6 | A 400-digit `raw_bpm` ends in a traceback. `82d05c1` refused that field cleanly. The cause is older (`schema.py:28`) | status 1 |
| C1 | An arm that never measures a pulse passes when one person in twelve runs (+70 BPM) and the rest walk (+20). It only sees who runs | 73 of 100. At +50 it is 15, at +40 it is 1 |
| C2 | An arm that measures only at rest passes when everyone is brought to one target heart rate | 96 of 100 at ±3 BPM, 58 at ±5, 22 at ±7 |
| C3 | An arm refuses the hardest maneuver for half the people. Coverage is pooled over states and reads 0.93 | 99 of 100 |
| C4 | A lagging average (α 0.60) that stays silent in the first window after a change. It uses the 20% abstention the lock allows | 0 of 60 honest, 54 of 60 |
| C6 | Twelve people labelled light in half of their windows and dark in the other half count as two groups of twelve. `fairness-gates` refuses that | PASS |
| C7 | Accepted windows are entered twice under new codes, same person, day and start | 0, then 100 of 100 |
| C8 | On `crf28` the arm works for ten people, and the records of the other fifty are left out. The JSON shows 10 people, the table nothing | 0, then 90 of 100 |
| C13 | `change-gates` prints "V-VI has 1 people" where `score` suppresses the group | – |
| F6 | People sit still, and the arm can read 30% of dark-skin windows. It repeats the person's usual rate in the others | 128 of 200. An arm that knows only resting means: 200 of 200. Own cohorts: 0 |
| F7 | Two of ten dark-skinned people never get a reading, and nobody else is affected. Only the JSON shows it | PASS |
| F10 | `--stratum-map` moves a failing group into a larger one. No report records the map | FAIL becomes PASS |
| F11 | A negative ITA cannot be written, because a token starts with a letter or digit (`schema.py:14`). The branch's own generator draws dark skin from −55° to 8° and light skin from 43° up | refused |
| F12 | The records of refused windows are deleted. Window counts are in the JSON only | 0, then 189 of 200 |

## Low

| Row | Finding |
|---|---|
| P6 | Present on `82d05c1`, now also behind both new commands: tracebacks for other 400-digit numbers, bad UTF-8, UTF-16 and deep nesting. In `aggregate` also for broken JSON |
| P11 | `schema.py` accepts a token that ends in a line break, `window.schema.json` accepts `day` as 1.0. Both are older |
| F15 | A file without `quality` fails as a whole, but G5 alone "passes" with 60/60 = 1.0 |
| F13, F14 | Ten reason names empty the defect list. Windows without a reference are counted once, not per group |
| C10, C14 | Refused resting windows do not lower the coverage. Windows that need no answer from a calibrated arm count as refusals |
| C12 | At ten people per tone, the smallest size accepted, an accurate arm passes 41 of 100. All ten must move by 10 BPM. At fifteen per tone it is 100 of 100 |
| E4 | The README's criterion B5 caps the full suite at 15.0 s. The README reports 15.764 s, and the later lock drops the cap without saying so. I measured 14.6 to 14.9 s on 3.9.6 and 8.5 s on 3.12 |
| E5 | On this branch one linked document, two `experiments/` paths and five commits named in the README do not exist. `change_gates.py:3` and `:8` cite two of them |
| X3 | `test_change_gates.py:299` starts a child process without `TMPDIR` and `PYTHONPYCACHEPREFIX`. Its cache lands in the checkout, against the cache rule of U6. *Added after the lock* |

F9 came out as expected, 0 then 197 of 200 when the `tone` label contradicts `mst` and `fst`. It is no
defect by the locked rule, since the README says that labels are trusted as supplied.

## What held

- **P7** 799 results of the older commands are byte-identical to `82d05c1`: 200 generated files (182 valid),
  the fixture, damaged files and aggregates, on Python 3.9.6, 3.12.16 and 3.15.3. The usage line that lists
  the commands was left out.
- **P9, P10** No person or window code in any report or message. The same bytes for shuffled lines and three
  hash seeds.
- **P6** 103 damaged inputs through four commands, 21 through `aggregate` and `export-v02`. None accepted, no
  value repeated.
- **P8** 20,000 records take under 0.6 s of CPU and 86 MiB per command. The cost grows linearly.
- **P11** `raw_bpm` and `quality` mean the same in both schemas.
- **C11, F16** One person with 40 times the windows, a 250 BPM spike, nine people, four people in a stratum,
  NaN, infinity, repeated codes and two strata for one person all fail or are refused.
- **C9** Resting windows from another day helped a simple arm in 0 of 100 cohorts at a day-to-day SD of 5 BPM,
  and in 13 at 12 BPM.
- **F8** With five people per stratum no unfair profile passed 5% of 500 cohorts. The closest had 4.6%, at one
  window each. The honest profile passed only 8% there and 83% with twelve windows.

## The branch's own evidence

| | |
|---|---|
| E1 | Holds. The three locked README sections are unchanged and the constants match them |
| E2 | **125 of 126 table cells reproduce.** `README.md:411` says 200/200 for the naive G1∧G2 of `zero_bias_high_variance_dark`. The code gives 0/200, and so did the prototype. An arm with 11.0 BPM error cannot pass a 5.0 BPM limit |
| E3 | Holds. 91 of 91 on Python 3.9.6, 3.12.16 and 3.15.3, and in reverse on 3.9.6 |
| E6 | Held when the plan was locked. Only `bench/` changes, all 11 commits have the right author and committer, and `82d05c1` is an ancestor. The newer `main` (`19f8449`) is not |

By the letter of the plan E2 alone would also mean HOLD. I would not hold a merge for that one cell.

## Other than expected

C1 passed 73 and not 80 or more, F6 (b) 64% and not 70%, C12 41 and not 50 to 90. C4 flips at α 0.60, not at
0.50. Many state labels do not slow the gates down (P8). The crash on a long `raw_bpm` is new, I had
expected it on `82d05c1` as well. The wrong cell in E2 was not expected at all. None of this changes a
severity.

## From HOLD to GO

The first four were tried together on the throwaway copy. The numbers are from there.

| | Repair | Closes | After it |
|---|---|---|---|
| 1 | Both gates run the protocol check of `score.Bench`, leave out in-sample windows, and report how many | P1, P2 | Both files refused |
| 2 | `change-gates` stops when only some windows carry the state or tone label | C5 | Both files refused |
| 3 | An accepted window is judged by its `bpm`. `raw_bpm` counts for refused windows only | F3, part of F2 | F3 0 of 200 |
| 4 | In G5 and G6 the better side counts with the smaller of its value and its accepted MAE, so it cannot look worse than it is. **This changes a locked rule and needs its own lock** | F1, F2, F4, F5 | F1 9, F2 0 and 0 of 200, F4 and F5 fail. Honest profile 199 of 200, as before |
| 5 | One README sentence: G5 and G6 rest on what an arm reports about itself and cannot catch a dishonest one | rest of F1 | – |
| 6 | Correct `README.md:411` | E2 | – |

With these the verdict becomes CONDITIONAL-GO, and the Medium rows are its conditions. Each needs a repair
or a sentence in the README. Most fall into three groups:

- *Show it in the tables:* coverage per state, people without a reading, window counts, the minimums, the
  groups and encodes compared, the stratum map. Covers C3, C8, F7, F10, F12, P5, X2.
- *Refuse it:* two tones for one person, the same person, day and start twice, an unknown subgroup key,
  numbers and bytes that cannot be read, counts of suppressed groups. Covers C6, C7, P4, P6, C13.
- *State it as a limit:* C1, C2, C4, F6, and P3 unless failed gates get their own exit status. F11 needs
  tokens or a field that can hold a minus sign.

## Reproduce

```sh
python3 -m unittest -v bench.test_unified_audit        # 44 tests, 8 s on 3.9.6, one process
python3 -m bench.test_unified_audit study              # the counts over many cohorts, 3 minutes on 3.12
python3 -m bench.test_unified_audit study F1 C5        # single rows
python3 -m bench.test_unified_audit legacy 200         # P7. Copy the file into a checkout of 82d05c1 to compare
```

Of the 44 tests, 32 reproduce a defect. Each demands the right behaviour and must fail with one stated
message at `6d3b7c4`. As soon as a reviewed file changes they run as ordinary tests, so they are the
acceptance tests for the repairs. On the throwaway copy the tests of all eight High rows passed that way.
One test (F9) is skipped as a stated limit. To accept another row, put the README sentence into `LIMITS`.
The other 11 check what held. The module adds about 8 s, which takes the full suite over the 15 s of B5 on
Python 3.9.6.

## Limits of this audit

- The rates describe invented cohorts. The cohorts of C1, C2, C3, C9 and F6 are mine and were chosen to be
  hard. Whether real recordings look like them is open, and that is why these rows are Medium.
- A runner who edits the references can pass anything. Only what a check of the file could see is counted.
- The repairs were tried to test the tests. They were not reviewed and are not on this branch.
- Every process ran one thread. To save time up to two ran side by side. While files of 20,000 records were
  measured, all processes together went over 150 MB for a few seconds, at most about 250 MB.
