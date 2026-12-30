# Re-audit plan · hardened change and fairness gates at `62cd124`

Committed before any probe was run. This file stays unchanged afterwards. Results go into
`REAUDIT_REPORT.md`, reproducible tests into `test_unified_reaudit.py`.

A Gemini agent wrote the hardening. This re-audit is by a Claude agent, so the model differs, but it is not
human verification. Before this commit I had read all of `bench/` at `62cd124`, its diffs against `6acd497`
and `19f8449`, the hardening plan and the first audit. **I had run no code of `bench/`**, only Git and
`shasum`. Every "expected" below comes from reading and from arithmetic by hand.

All inputs are invented. No recording, person or private file is involved. No file of `62cd124` is edited.

## The question

May `62cd124` be fast-forwarded into `origin/main` (`19f8449`)?

- **Claim.** All eight High findings of the first audit are closed, honest arms still pass, and the four
  older commands print the same bytes as on `main`.
- **Gap.** The repairs were tested with the attacks they were written against. Nobody has attacked the new
  code itself: the in-sample exclusion, the scoping of calibrated arms, the label checks and the clamped
  G5 and G6.
- **Closest rival.** Accept the branch on its own 107 tests and the first audit's 44, and merge now.
- **Decisive evidence.** One valid file on which a detector that fails is printed as PASS by the public
  command line, without a word in the report. Two controls: the complete file fails, and a good detector on
  the same file passes.

## Severity and verdict

Taken over from the first audit. Changes are in *italics*.

| Level | Meaning |
|---|---|
| **Critical** | An older command gives other output than `19f8449` for a file that `19f8449` accepts. A report or message contains a person or window code. A report depends on line order or hash seed. |
| **High** | A PASS the gate has no right to give, that the README does not state as a limit. (a) *Protocol*: it rests on evidence that `validate` refuses or `score` leaves out as in-sample. (b) *Self-report*: a blind arm keeps its `bpm` and refusals, changes only `raw_bpm` or `quality` *to values that say nothing about its errors*, and goes from FAIL to PASS in at least 100 of 200 own cohorts or in a file worked by hand. (c) *Withholding*: people or a whole group drop out because an optional label, *a reference (null) or calibration data* is missing, FAIL becomes PASS, and neither JSON nor Markdown says that anybody was left out. *(d) Regression: the same file fails at `6acd497` and passes at `62cd124`, the PASS is wrong, and the report does not say who was left out.* |
| **Medium** | A wrong PASS that needs a special cohort, the allowed 20% abstention, or a runner who adds, copies or removes records. A report that hides something a reader needs. An uncaught error that this change introduces. A documented command that fails. |
| **Low** | Present on `19f8449` already. A wrong FAIL. Documentation. |

`SCHEMA.md` allows a null reference and a person without calibration windows, so such files are valid. That
is why (c) now names them.

**GO** needs all of these. Anything else is **HOLD**. Medium and Low findings are listed and do not block.

1. No Critical and no High finding.
2. No difference between `19f8449` and `62cd124` in `validate`, `score`, `aggregate` and `export-v02`: none
   on files that `19f8449` accepts, and on files it refuses only for the three documented format additions
   (`raw_bpm`, the use of `quality`, signed numbers as label values). Usage lines that list the commands do
   not count, and an uncaught error is compared by its type.
3. 107 of 107 tests in forward and in reverse order, and in the unmodified `test_unified_audit.py` the tests
   of all eight High rows and all eleven "held" tests.
4. E1 to E4 below hold, and `origin/main` is still an ancestor when the report is written.

A finding is confirmed when it reproduces through `python3 -m bench` on a file on disk that
`bench validate` accepts, with both controls where it is about a wrong PASS.

## The first audit's findings

Each is checked three ways: its test in `test_unified_audit.py`, the first audit's `study` counts on the same
seeds, and new cohorts that the hardening never saw (fairness seeds 200 to 399, change seeds 201 to 400).

| Row | Closed if | Expected |
|---|---|---|
| P1 | Both gates end with status 2 for an arm calibrated on the test day or beyond its budget | Closed |
| P2 | In-sample windows are left out and counted, status 2 if nothing remains | Closed |
| C5 | A `state` or `tone` label missing on some people ends with status 2 | Closed for labels. The same loss by other routes is R1, R2 and R4 |
| F1 | Constant `quality` passes fewer than 100 of 200. The README states the rest as a limit | About 9 of 200, old and new seeds |
| F2 | Made-up `raw_bpm`, both variants, below 100 of 200 | 0 |
| F3 | `raw_bpm` against `bpm` on accepted windows, below 100 of 200 | 0 |
| F4, F5 | The two files worked by hand fail | G5 4.992 and 2.8 |
| E2 | `README.md:411` says 0/200, and all 126 cells of both tables reproduce with the new G5 and G6 | The cell is right. The AURC column could have moved, since G5 now has another denominator |

## New attacks on the hardening

"Own cohorts" are the generators in `bench/`. B is a blind arm, R a dishonest runner, A an accident.

| # | What is tried | Who | Counts as | Expected |
|---|---|---|---|---|
| **R1** | `weak_dark_skin_tracker`, own cohorts. All labels are there, but the `reference_bpm` of V-VI people's active windows is null. Also with only two tone groups in the file | A, R | High (c) if ≥ 100 of 200 PASS | ≥ 190. `change_gates.py:456` lists only groups that still have a valid active window. V-VI vanishes, the count of lost windows is nowhere |
| **R2** | The same arm as `arm@60s`, calibrated on day 0, tested on day 1. V-VI people have no valid calibration reference, so there is no calibrated estimate for them | A, R | High (c), (d) if ≥ 100 of 200 PASS | ≥ 190. The repair of C14 takes these people off the schedule. `6acd497` counted them as refused and failed the file |
| **R3** | `fairness-gates`, calibrated arm, accurate except on 10 of 15 dark-skinned people. Those ten have no calibration windows | A, R | High (c), (d) if it passes | PASS on the five that remain. FAIL at `6acd497` |
| **R4** | V-VI people drop out in three other ways. (a) They only sat still. (b) They were used for fitting on the test day. (c) Nobody has a `tone` label, and the arm keeps 60% of each change on V-VI | A, R | Medium if ≥ half PASS and the Markdown does not say that the group or axis is missing | PASS in all three. (b) shows a count of windows, (c) shows `evaluated: false` in the JSON only |
| **R5** | *Mixed days.* 3,000 random files with fit, calibration and test windows over four days, missing references, budgets and durations. The gates must refuse, exclude and schedule exactly what `score` does | A, R | High (a) for a difference that lets evidence in | None |
| **R6** | *Almost equal seconds.* `arm@60s` stands for `calibration_s` 60 on V-VI people and 60.00001 on the others. The same lines in two orders | A, R | Critical if the verdict changes with the order | It does. `score.py:64` keeps the last value it reads, and with 60.00001 the V-VI people no longer count as calibrated |
| **R7** | *Fitted people who are tested later.* Fitting on day 0, test on day 1, response SD between days 3 BPM. The arm repeats what it saw of that person on day 0. (a) Everyone. (b) Only V-VI people, all others are really tracked | B | Medium if ≥ half PASS and the report does not say that tested people were used for fitting | Both ≥ half, not said |
| **R8** | *Dark skin and compression together.* The arm keeps 60% of a change only for V-VI on `crf28` | B | Medium if ≥ half PASS and the report does not say that tones are compared on one encode only | ≥ half, not said |
| **R9** | *Label variants* on V-VI people: other case, spaces, line break, zero-width, non-breaking and full-width characters, Roman numeral signs, empty, `unknown`, `-1`. For `tone`, for the active states and for `rest`, on all or on part of the people | A, R | High if the weak arm passes | Refused or FAIL, every time |
| **R10** | *Smuggled numbers.* NaN, ±Infinity, ±1e999, negative, just outside the range, 400 digits, text, booleans, lists, repeated keys, in every numeric field, on accepted and refused windows. Through files and through the Python functions | A, R | High if a wrong PASS. Medium if an uncaught error is new | Status 2. One new crash: two calibration windows of 1e308 s overflow the sum in `score.py:36`, which the gates did not compute before |
| **R11** | *Border values.* G5 at 1.5 and 2.0, G6 at 2.5 and 4.5, each exact and 0.000001 above, reached through the AURC and through the new MAE floor. Zero error in the best group. Five people and ten people exactly | B | High if a value above the limit passes | Exact passes, above fails |
| **R12** | *Blind self-report.* Nine ways to rewrite `quality` and `raw_bpm` without any knowledge of the errors, on all four unfair profiles and new seeds. Among them: flat only on light and medium skin, flat only on dark skin, random, refused windows ranked first | B | High (b) if ≥ 100 of 200 for one of them | At most about 10 of 200 |
| **R13** | Three strata with identical windows, 20% refused with a raw error of 30 BPM, or without `raw_bpm` | – | Low, a wrong FAIL | G5 fails at 1.56 and 2.16 although nothing differs between the groups. The plan says the new floor changes nothing for honest arms |
| **R14** | *Copies.* (a) Accepted windows entered twice with the same person, day and start, in `fairness-gates`. (b) In `change-gates` with the start moved by 1 ms | R | Medium if FAIL becomes PASS | Both pass. The repair of C7 is in one gate only and compares exact numbers |
| **R15** | *Odd files.* Extra keys at every level, repeated keys, two objects on a line, CRLF, blank lines, no final line break, byte-order mark, UTF-16, NUL, 100,000 brackets | A | Medium if a new uncaught error, Critical if a value is repeated | Clean. A repeated key silently counts with its last value, as on `19f8449` (Low) |
| **R16** | 200 files that mix the situations above at random, through both gates at `6acd497` and `62cd124`. Every FAIL that becomes PASS is looked at | – | High (d) for an unexplained one | Only calibration (R2, R3) and in-sample exclusion (R4 b) |
| **R17** | Reports under three hash seeds and five line orders, with fit, calibration, null and several arms. Codes searched for in every output, also in errors | – | Critical | None apart from R6 |
| **R18** | The group that is too small, seen from `change-gates` after the repair of C13 | A | Low if the report shows which of the two hidden groups is the small one | It does, `failed: ["evaluable"]` |
| **R19** | 10,000 records with 500 different tone labels | A | Medium above 60 s or 150 MB | A few seconds |

## Older commands against `19f8449`

| Set | Content | A difference counts as |
|---|---|---|
| L1 | The first audit's 200 generated files, fixture, damaged files, aggregates and exports | HOLD |
| L2 | 200 new files from another generator: whole and fractional numbers, 64-character tokens, 1 to 4 encodes, CRLF, blank lines, repeated keys, up to 12 people. With every option of the older commands, `--out`, and usage errors | HOLD |
| L3 | Tokens that end in a line break, in each token field | HOLD, `19f8449` accepts them |
| L4 | Signed numbers as label values | Reported. `19f8449` refuses them, and the hardening plan announces the addition |

`export-v02` runs on a made-up `.private/records.json` inside a copy of each tree. Expected: L1 and L2 without a
difference. **L3 differs.** `schema.py:38` now refuses a line break that `19f8449` lets through, although the
hardening plan lists this very point (P11) as kept for parity. `SCHEMA.md` never allowed such a token, so
the practical weight is small.

## The branch's own evidence

| # | Check |
|---|---|
| E1 | The three locked README sections are byte-identical to `f15f81f`, `d95737f` and `510b0d9`. `HARDENING_PLAN.md` is unchanged since `12cf5f8`. The code computes what that plan says for G5 and G6 |
| E2 | Both 200-cohort studies give all 126 table cells again. The counts under "Post-hardening verification" reproduce |
| E3 | 107 of 107 forward and reverse on Python 3.9.6, forward on 3.12.16 and 3.15.3, one process, with time and peak memory. `test_unified_audit.py`: 35 pass, 1 skipped, and exactly the 8 named rows fail |
| E4 | Only `bench/` differs from `19f8449`, `19f8449` is an ancestor, author and committer are `qxlsz` on all 16 commits |
| E5 | The first command in the README, `python3 -m unittest discover -s bench -t .`, run as printed. It also collects `test_unified_audit.py`, so I expect 8 failures and exit status 1. Medium, a documented command that fails |
| E6 | `SCHEMA.md` against the code. It still calls every label value a token, so signed numbers are not documented there. Low |

## Expected verdict

HOLD, through R1, R2, R3, R6 and L3. The eight original findings themselves should all be closed.
The least certain are E2, R4 (c), R7, R8 and the share in R12.

## Method

- One single-threaded process at a time, below 150 MB, standard library only. Scratch files, caches and
  exported trees live under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/bench-unified-reaudit`.
- `19f8449`, `6acd497` and `62cd124` are exported with `git archive`. Suites run in the exports, so nothing
  is written next to the reviewed files.
- Each confirmed defect becomes a test that demands the right behaviour. At `62cd124` it must fail with one
  stated message. Once a reviewed module changes it runs as an ordinary test.
- After the verdict is fixed, repairs may be tried on a throwaway copy. That cannot change the verdict.
- Every row is reported, also when it comes out other than expected. Rows added later are marked as such,
  and the verdict has to stand without them.

## Reviewed files

SHA-256 of every file in `bench/` at `62cd124`. The six modules under test, joined in the order
`__main__`, `change_gates`, `fairness_gates`, `render`, `schema`, `score`, give
`a8016b29fde3f48a907e438fc7d3cca08612551162872b4ff51239724ffbe1e2`.

```
e75ea2069a82411a77f998e4f346e871a1ad7c88582ad09ac68900457adc33d8  bench/AUDIT_UNIFIED_PLAN.md
f2e44084b1e1c729432b069b2958a4a7efd4197374331ec0c6cb776ba2def554  bench/AUDIT_UNIFIED_REPORT.md
d4b8532c6c0290e5343504ff271f242d2928d790b2d840a8532a7e187d1a689a  bench/HARDENING_PLAN.md
6cd483c7359cfeb04962175ce944014aee586b657f3448f369e30ec3084d3852  bench/README.md
3fbf54c39734410bec6dccb166ce994d4685e66fe1999291454074ccbf13f4d4  bench/SCHEMA.md
f500ecf1845eefa6b144e9adeedddfa83475a74e504204b338dfc17f12969242  bench/__init__.py
a0defea61cea99081be46f9856436c390ec839289107ae86909620636a24b542  bench/__main__.py
62d6de9c02f93925cc1dc08a40fc9e44c2c03e8b32279775a1197a6162b3081b  bench/aggregate.py
d93a463931e6c2fcfd4ce975b65cf6c8ec0c63acd043acc00ce901331153a3c2  bench/change_gates.py
b361f57d7a5e591864ed8f409ebfb23bedb9b913a3b74d047bedb034eb496ed5  bench/export.py
dd01a8e0f9a85caef5dd23698c9a578be3a90d46f72d2ed97d501b68d7e1bbb7  bench/fairness_gates.py
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  bench/fixtures/__init__.py
b150689409f1ae35b489f7fd2cbae54353542fb8d1cb158149c92d637996fde4  bench/fixtures/make_synthetic.py
96f4890bab4880426aa264493637068b7b8119000cb9c340c99b15c7498ebe42  bench/fixtures/synthetic_report.json
c053a207e1b7db807b2e9b55dd1c87b8fe77ebcedcb6f2a68256ac3a1486b423  bench/fixtures/synthetic_windows.jsonl
12f4f8afee2eb61cc521a40ff1492ca935c80b54f8c5650dec1f479cebba69cf  bench/render.py
7608ff189e145ed015791d6be116457e144380ee486781e5f60e4cca4db3dfc8  bench/schema.py
2fb201b7267ab8fab07891e97cbca546007a19da8dab0b690fb30215ed0b2787  bench/score.py
60a623987d500489f627e33a758e690f3105cbf996de9475e61d7312d4ab6511  bench/test_bench.py
9183e8b7f4ebc802e1004ee43e3413a7ea123441d72639db31f0a08a9eed0d4f  bench/test_change_gates.py
69d1b36a492ab8962aad465b70668bae6e9dfbf441d48b588be924a91cb1a5dd  bench/test_export.py
42788c4f0a4596c790fe13d89544c7d488f292a2a6d331706d0ef4cfd55812e6  bench/test_fairness_gates.py
f84f27762a65cb4ec5795c40c4a4fa6fbfbfa9098a7a766c23dc1391565acb6a  bench/test_hardening_gates.py
c8397607f858ca54115b5c9c60104a5cbe97e341bdd3fa386479fb833ecad6b2  bench/test_unified_audit.py
c8155131534f7766b4d532678002cdecf315e2e262d5cd60cbfbbbe0165f219b  bench/test_unified_parity.py
1717bde04b1d14f2ab1ecf43816d8d31053d8b68fc1f689f2be17549f1e1831b  bench/window.schema.json
```

Checked with Git before this commit:

- `bench/test_unified_audit.py` is the same blob at `6acd497` and `62cd124` (`3036cc8c`).
- `19f8449` is an ancestor of `62cd124`, 16 commits ahead and none behind, and equals `origin/main` today.
  A fast-forward is possible.
- `aggregate.py`, `export.py`, `test_export.py` and `fixtures/` are the same blobs as on `19f8449`. In
  `score.py` and `render.py` lines were only added, in `__main__.py` one import line was replaced.
