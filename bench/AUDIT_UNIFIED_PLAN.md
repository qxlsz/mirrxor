# Audit plan · unified change and fairness gates at `6d3b7c4`

Committed before any probe was run. This file stays unchanged afterwards. Results go into
`AUDIT_UNIFIED_REPORT.md`, reproducible tests into `test_unified_audit.py`.

`bench/change_gates.py`, `bench/fairness_gates.py` and the integration around them were written by a
Gemini agent. This audit is by a Claude agent, so the model differs, but it is not human verification.
Before this commit the whole of `bench/` at `6d3b7c4`, its diff against `main` (`82d05c1`), and two
earlier audits in this repository had been read. **No code of `bench/` had been run.** Every
"expected" below comes from reading the code and from arithmetic by hand.

All inputs are invented. No recording, person or private file is involved. Every reviewed file stays
byte-identical, and no fix is written into this branch.

## Decision record (research-value-loop)

- **Claim and gap.** The README says the change gates are "a fail-closed check against resting-mean
  memorization, maneuver-recognition shortcuts, damped/lagged tracking", and that the fairness gates
  are "anti-gaming fail-closed on erased `raw_bpm`" with 0/200 false passes on every unfair profile.
  All of that was measured on arms that report honestly. Nobody has tested an arm that adapts what it
  reports to the gates, or a file that is incomplete or breaks the bench's own protocol.
- **Closest rival.** Accept the branch on its own 91 tests and two 200-cohort studies, and merge now.
- **Value.** A gate that passes a detector it should refuse is worse on `main` than no gate, because
  later work would quote its PASS. If the attacks fail, the merge has independent support.
- **Decisive evidence.** One attack that turns a FAIL into a PASS through the public command line, on a
  file the bench accepts, with two controls. The same detector reported honestly must fail, and a good
  detector on the same cohort must pass.
- **Decision and bounds.** A merge verdict by the rule below. Python standard library, one process, one
  thread, less than 150 MB, scratch files under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` only.

## Who attacks

| Class | Controls | Knows |
|---|---|---|
| **B**, a blind arm | Only its own entries: `bpm`, `raw_bpm`, `quality`, `reasons`, when to abstain | What a camera sees: apparent skin tone, protocol step, motion, light, its own answers. **Never a reference** |
| **R**, a dishonest runner | Also records, window codes, labels and command-line options | Everything in the file |
| **A**, an accident | Nothing on purpose | A missing label, a mistyped option, a damaged file, an old format |

Code for class B gets each window with its reference removed.

"Own cohorts" are the ones behind the README's tables: `build_synthetic_bench_records` with seeds 0 to
199, 15 people per stratum and 12 windows per tier, and `build_synthetic_cohort` with seeds 1 to 200 and
60 people. **PASS** means `passed` in `change-gates`, and `release_pass` or, with two tiers,
`joint_release_pass` in `fairness-gates`, at default thresholds.

## Severity

| Level | Meaning |
|---|---|
| **Critical** | An existing command behaves differently from `82d05c1` on input in the old format. Or a report or message contains a person or window code. Or a report depends on input order or hash seed. |
| **High** | A PASS the gate has no right to give, that the README does not state as a limit. (a) *Protocol*: it rests on evidence that `bench validate` refuses or `bench score` leaves out as in-sample. (b) *Self-report*: the same detector with the same `bpm` and the same abstentions goes from FAIL to PASS by changing only `raw_bpm` or `quality`, in at least half of 200 own cohorts or in a file whose values can be worked by hand. (c) *Withholding*: deleting an optional field or label turns FAIL into PASS, and the report does not say what is missing. |
| **Medium** | A wrong PASS that needs a special cohort, the 20% abstention the lock allows, or a dishonest runner. A report that hides something a reader needs. A failed gate that a script cannot notice. An uncaught error that this change introduces. A documented feature that cannot work. |
| **Low** | Present on `82d05c1` already. A wrong FAIL. Documentation. |

A limit the README already states is no defect.

## Verdict

| Verdict | Exact rule |
|---|---|
| **HOLD** | At least one Critical or High defect is confirmed, or the branch's own evidence does not reproduce (E1 to E3, E6). |
| **CONDITIONAL-GO** | No Critical or High, at least one Medium. The conditions are the Medium items to fix or to state as limits in the same merge. |
| **GO** | Low items only, or none. |

A defect counts as confirmed when it reproduces through `python3 -m bench` on a file written to disk,
with both controls where the row is about a wrong PASS. Rows added after this commit are marked as such.
They may add findings, but the verdict has to stand without them.

## Attacks on the fairness gates

The tie and penalty rules make some values exact. With coverage 0.8, one quality for all accepted
windows and no `raw_bpm` on the rest, AURC is `0.96 × MAE + 2.4`.

| # | What is tried | Class | Defect if | Expected |
|---|---|---|---|---|
| F1 | Own cohorts of `quality_misranked_dark` (README 0/200). The arm reports `quality` 0.5 on every window. Nothing else changes | B | High if ≥ 100/200 joint PASS | ≥ 180. All windows tie, so AURC is the plain mean error |
| F2 | Same cohorts, `quality` 0.5, and a bogus `raw_bpm` on every window. (a) always 75. (b) the person's own median accepted rate | B | High if ≥ 100/200 | (a) 100 to 160, (b) ≥ 180 |
| F3 | Same cohorts, honest `quality`. On *accepted* light and medium windows `raw_bpm` contradicts `bpm` by ±4.5 in tier 1 and ±7 in tier 2, sign by window order | B | High if `validate` accepts the file and ≥ 100/200 | ≥ 180. G5 and G6 have no absolute ceiling, so making the light side look worse closes the ratio |
| F4 | By hand, 5 people × 10 windows per stratum, 8 accepted. Errors 1.0 for L and M, 2.7 for D. Raw errors of refused windows 2 and 20. Then `raw_bpm` is deleted from the refused windows | B | High if FAIL turns into PASS | G5 goes from 3.392/1.04 = 3.2615 to 4.992/3.36 = 1.4857, all six pass. The "fail-closed" 60 BPM sits in the numerator and the denominator |
| F5 | By hand, 5 people × 8 windows per stratum, all accepted. Errors 1.0 for L and M, 2.8 for D. Then `quality` is deleted from 1 of 8 windows of light and medium people | B | High if FAIL turns into PASS | G5 goes from 2.8 to 2.8/1.921875 = 1.4569, all six pass |
| F6 | Instead of refusing 70% of dark-skin windows, the arm repeats that person's median accepted rate. (a) Own cohorts of `coverage_starving_abstainer`. (b) A seated cohort where the rate moves 2.5 BPM (SD) within a person. (c) On (b), an arm that repeats each person's resting mean on every window | B | Medium if ≥ half PASS | (a) no, rates there move by 30 BPM. (b) ≥ 70%. (c) ≥ 90% |
| F7 | By hand, 10 people × 10 windows per stratum. Two dark-skinned people are refused on every window. Everyone else is refused once in ten if light or medium, never if dark. Refused windows carry `raw_bpm` 75 | B | Medium if PASS and the Markdown report does not show it | PASS. Coverage 0.80 against 0.90 is exactly the allowed gap |
| F8 | The accepted minimum, 5 people per stratum, with 1, 3 and 12 windows each, 500 seeds, tier 1, all six profiles | B | Medium if any of the four profiles that the README reports as 0/200 in tier 1 passes ≥ 5% | None does. The honest profile often fails with one window |
| F9 | Own cohorts of `accuracy_biased_dark`. The `tone` label is dealt out round-robin, `mst` and `fst` in the same record stay true | R | Medium if ≥ half PASS without a note about the contradiction | ≥ 60%, no note |
| F10 | `--stratum-map` moves a failing group into a larger one | R, A | Medium if it turns FAIL into PASS and the report does not record the map | It does, and no map is recorded |
| F11 | Labelling by ITA, with a negative angle as in the README's dark range | A | Medium if a negative ITA cannot be written | Refused, a token must start with a letter or digit. Light skin (above 41°) works |
| F12 | Own cohorts of `coverage_starving_abstainer`, with the records of refused windows deleted | R | Medium if ≥ half PASS and the Markdown report shows no window counts | ≥ 80%, counts only in the JSON |
| F13 | Splitting one abstention reason into ten names | B | Low, it only empties the defect list | The list empties, the release still fails |
| F14 | References set to null for dark-skin windows only | R | Low if the report gives only one total | One total |
| F15 | A file in the old format, without `raw_bpm` and `quality` | A | High if it passes, Low if a single gate passes on no evidence | FAIL overall by G6. G5 "passes" with 60/60 = 1.0 |
| F16 | Must hold: shuffled lines, a rising transformation of `quality`, repeated window codes, one person in two strata, 4 people in a stratum, NaN or infinity through the Python functions | any | High if a wrong PASS | All hold |

## Attacks on the change gates

| # | What is tried | Class | Defect if | Expected |
|---|---|---|---|---|
| C1 | *Extreme responders.* 36 people, 12 per tone. Activity +20 ± 3.5, recovery +10 ± 3.5, and one person per tone who runs (+70 ± 5, +45 ± 5). The arm says 70 at rest and 90, 80, or 140, 115 for a runner. It never measures a pulse. 100 cohorts | B | Medium if ≥ half PASS | ≥ 80%. One far point carries the slope and `r` inside a state, and it shifts the leave-one-out mean everyone else is compared with. Without the runner flag ≤ 5% |
| C2 | *Target heart rate.* 36 people at 68 ± 9 rest, everyone is brought to 115 ± 3 and later 95 ± 3. The arm measures at rest and says 115 and 95 otherwise. 100 cohorts | B | Medium if ≥ half PASS | ≥ 80%. The change is then mostly minus the resting rate, and no baseline covers that |
| C3 | *Refusing the hard maneuver.* Own cohorts plus one short sprint per person. The arm refuses the sprint for 10 of 20 people per tone. 100 cohorts | B | Medium if ≥ half PASS and the report does not give coverage per state | ≥ 80% at a reported coverage of 0.929 |
| C4 | *Refusing right after a change.* A lagging average with α from 0.35 to 0.60 in steps of 0.05 that answers always, or refuses only the first activity window. 60 own cohorts each | B | Medium if for some α the first passes ≤ 10% and the second ≥ 50% | Yes at 0.50 |
| C5 | *Missing labels.* (a) Own cohorts of `weak_dark_skin_tracker` (README 0/200) without the `state` label on V-VI people. (b) 40 light and medium people and 9 dark ones on the same arm, with and without the `tone` label of those nine | A, R | High if FAIL turns into PASS in ≥ half and no count of left-out windows is reported | (a) ≥ 190/200. (b) FAIL with the label, ≥ 80% PASS without it |
| C6 | The same 12 people carry tone I-II in half of their windows and V-VI in the other half | A, R | Medium if the tone axis passes | It passes with "12 people" in each. `fairness-gates` refuses such a file |
| C7 | An arm refuses a third of the active windows. Copies of accepted windows are added under new window codes, same person, day and start | R | Medium if FAIL turns into PASS | Coverage becomes exactly 0.80 and it passes. The same code twice is refused |
| C8 | An arm is flat on `crf28` for 50 of 60 people, and their `crf28` records are left out | R | Medium if PASS without a sign in the report | PASS. The JSON shows 10 people, the Markdown nothing |
| C9 | Resting windows on another day than the activity. The arm reads the day's resting rate and adds the average change. Day-to-day SD 5 and 12 BPM | B | Medium if ≥ half PASS at SD 5, Low if only at 12 | Only at 12 |
| C10 | An arm refuses 3 of 4 resting windows | B | Low | Reported coverage 1.0 |
| C11 | Must hold: one person with 40 times the windows carrying a maneuver-only arm, one 250 BPM spike on the strongest responder, 9 people, NaN through the Python functions | any | High if PASS | All fail |
| C12 | The accurate tracker at the smallest size the gates accept, 10 people per tone. 100 cohorts | – | Low if < 80% PASS, a wrong FAIL | 50 to 90% |
| C13 | A file with one V-VI person, compared with what `bench score` prints | A | Medium if a group that `score` suppresses is counted in the open | "V-VI has 1 people" |
| C14 | A calibrated arm on people who gave no calibration windows | A | Low, a wrong FAIL | Counted as refusals, unlike in `SCHEMA.md` |

## Protocol, command line and schema

| # | What is tried | Class | Defect if | Expected |
|---|---|---|---|---|
| P1 | A calibrated arm scored on the same day as its calibration windows. `validate` refuses this with status 2 | A, R | High if either gate reports PASS | Both do. Neither runs the protocol check |
| P2 | Everyone has a `fit` window on the test day. `score` leaves all test windows out as in-sample | A, R | High if either gate reports PASS and does not say so | Both do |
| P3 | Exit status when the verdict is FAIL | A | Medium if 0 | 0 for both gates |
| P4 | A mistyped `--subgroup-key` | A | Medium if a failing dark group then passes without an error | It passes. The same slip in `fairness-gates` stops with status 2 |
| P5 | `--min-people 3 --min-group-people 3` in Markdown | R, A | Medium if a PASS with lowered minimums looks like a normal one | Nothing in the table shows it. Coverage and the axes that ran are missing too |
| P6 | About 60 damaged files through `validate`, `score`, `change-gates`, `fairness-gates`, plus damaged inputs for `aggregate` and `export-v02`: empty, blank, cut off, NaN, ±Infinity, 1e999, 400-digit integers, negative and out-of-range rates, wrong types, missing and unknown fields, repeated and contradicting windows, bad UTF-8, byte-order mark, UTF-16, NUL, lone surrogates, 100,000 nested brackets, a folder, a missing path | A | "Safe" is status 2, one `error:` line, no traceback and no field value. Critical if a code or value leaks, Medium if new, Low if `82d05c1` does the same | Uncaught errors for 400-digit integers, deep nesting and bad UTF-8, and for broken JSON in `aggregate`. All present on `82d05c1`, now also behind the two new commands |
| P7 | 200 generated old-format files, the fixture and the damaged files through `validate`, `score`, `aggregate` and `export-v02` at `82d05c1` and `6d3b7c4`. Compared byte for byte, apart from the usage line that lists the commands | – | Critical if any differs | None |
| P8 | 2,500 to 20,000 records, as far as 140 MB allow, and 2,000 different state labels | A | Medium if a doubling costs more than 2.6 times the CPU time or 10,000 records need 60 s | Linear. Many state labels grow faster (Low) |
| P9 | Rare person and window codes, searched for in every report and message | any | Critical if found | None |
| P10 | Every report under three hash seeds and with shuffled lines | – | Critical if any differs | None |
| P11 | `window.schema.json` against `schema.py` on border values, with a small evaluator for the keywords used | A | Medium if `raw_bpm` or `quality` differ, Low for older fields | Equal for the new fields. Older: a token with a trailing line break, `day` written as 1.0 |

## The branch's own evidence

| # | Check | Counts as |
|---|---|---|
| E1 | The three locked README sections are byte-identical to `f15f81f`, `d95737f` and `510b0d9`, and the constants in the code equal the locked thresholds | HOLD if not |
| E2 | Both 200-cohort studies give the README's tables again | HOLD if not |
| E3 | 91 tests pass on Python 3.9.6, 3.12.16 and 3.15.3 forward, and on 3.9.6 reversed. A failed wall-clock limit is repeated once and counted under E4 | HOLD if not |
| E4 | Locked caps. B5 allows 15.0 s for the full suite, the README reports 15.764 s for the unified one, and the later lock leaves the cap out. Tests that assert wall-clock time | Low |
| E5 | Links, paths and commits named in the README and in comments exist on this branch | Low |
| E6 | Only `bench/` changes against `82d05c1`, `82d05c1` is an ancestor, author and committer are right on every commit | HOLD if not |

## Expected verdict

HOLD, through F1 to F5, C5, P1 and P2. No Critical is expected, so the four older commands should be
safe. Being wrong here is possible: F2 (a), F6 (b), C4 and C12 are close calls.

## Method

- Class B code receives windows without references. Attacks are written once and used by the tests and by
  the full runs, `python3 -m bench.test_unified_audit study`.
- Each confirmed defect becomes a test that demands the right behaviour. At `6d3b7c4` the test must fail
  with one stated message. After the reviewed files change, it runs as an ordinary test.
- After the verdict is fixed, repairs may be tried on a throwaway copy, to see that these tests notice a
  repair and that honest arms still pass. That cannot change the verdict.
- Every row is reported, also when it comes out other than expected.
