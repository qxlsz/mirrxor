# Temporal network audit against Pulse v0.4

Independent evaluator for a future temporal network, compared with the two
frozen Pulse v0.4 candidates on **prior data replay only**. Standard library
only (tested with Python 3.9.6). Nothing here imports `pulse/`, runs a
model, reads recordings, uses the network or costs anything. No candidate
has been scored. Tests use invented windows and the tracked public counts.

**Research only.** A pass says a frozen candidate was no worse than v0.4 on
these replay gates and had fewer errors over 10 BPM. All three groups were
already used to judge earlier models, so a pass is not held-out evidence
and makes no claim about accuracy, other people or release. The [card
restrictions](../pulse/README.md) and release hold stay in place.

## Run the safe checks

From the repository root:

```sh
python3 -m unittest discover -s temporal_audit
python3 temporal_audit/temporal_audit.py lock
python3 temporal_audit/temporal_audit.py frozen
```

`frozen` exits 1. That is the recorded result, pinned in
[frozen-report.json](frozen-report.json).

## What is locked

[lock.json](lock.json) and the evaluator are pinned by `lock.sha256`. The
SHA-256 of that manifest is the lock id, printed by `lock`. Every mode
refuses to run when a pinned file differs. A candidate must cite the lock
id in its freeze record, so the gates cannot move after a candidate exists.
Changing a gate means a new lock commit before the candidate is frozen.

* Replay groups are ranks 23–32, 41–48 and 49–56 with control seeds
  9000–9099, 10000–10099 and 11000–11099. FIT is the same 28 ranks as v0.3
  and v0.4. Pilot ranks 3 and 5 stay excluded.
* **Ranks 57–64 and seeds 12000–12099 are reserved.** A file naming one,
  or a freeze listing one in fitting, is refused before anything is scored.
  Every output carries `holdout_eligible: false`. Opening the holdout is a
  separate decision that this evaluator never makes.
* Required baselines are single-window v0.4 (`single`, db17e90) and offline
  v0.4 (`offline`, 01f5f0c). Expanded v0.3 (`expanded`, 4b15023) is
  optional and described without gating. Each baseline file must reproduce
  its published counts in [v04-results.json](../pulse/v04-results.json).
* `pulse_audit.py` is the unchanged audit from `qxlsz/pulse-audit-v04` at
  1a8a18f. It supplies the split, pairing and integrity checks and the
  secondary gates reported for v0.4.

## Checks

Gates use pooled replay, 208 attempts per encode, against each required
baseline. CRF 43 is reported and never gated on coverage or yield.

| Check | Fails when | Needs |
|---|---|---|
| `lock` | never fails, a mismatch is refused. Warns when other frozen candidates were scored on this replay before | both |
| `baseline_replay` | a baseline file does not reproduce the published v0.4 counts or control accepts | both |
| `disjoint_splits` | a participant is scored in two groups or outside its group, a FIT or pilot rank is scored, the candidate was fitted outside FIT, or a control seed leaves its block | windows |
| `paired_encodes` | any model lacks one of the 624 scheduled attempts, repeats one, or labels differ across encodes or models | windows |
| `noise` | any of 10 negative kinds is accepted once, or any 60/90/120 BPM control is missed or not exact, in any of three blocks of 100 seeds | both |
| `coverage` | accepted readings on originals or CRF 28 fall below 90% of the baseline count. Warns on any fall | both |
| `all_window_yield` | within-5 readings per all scheduled attempts on originals or CRF 28 fall below 90% of the baseline count. Warns on any fall | both |
| `over10` | errors over 10 BPM exceed the baseline over all encodes, or on originals. Warns on a rise in any group and encode | both |
| `paired_regressions` | any reading the baseline had within 5 BPM becomes an error over 10 BPM. Warns on errors over 10 on baseline abstentions and on more within-5 readings or participants lost than gained | both |
| `aggregate_integrity` | counts, transitions and claimed statuses cannot all be true together | both |
| `improvement` | errors over 10 BPM over all encodes are not strictly fewer than the baseline | both |

Verdicts are `fail`, `no_improvement` when only `improvement` fails,
`incomplete` when a check could not run, `pass`, and `refused`. Exit codes
are 0 for pass, 1 otherwise and 2 for a refusal. The 90% retention follows
the [v0.4 protocol](../pulse/V04.md). The zero-tolerance gates follow the
[pairwise plan](../pulse/PAIR-PLAN.md), without its fixed acceptance mask.

## Frozen aggregates

`frozen` replays the gates on [pair-replay.json](../pulse/pair-replay.json)
with the last frozen proposal, pairwise reranking at ff1c44e, as candidate.
It changed no reading, so its counts equal single-window v0.4.

* Against `single` it is `no_improvement`: 20 errors over 10 BPM before
  and after, nothing corrected, withheld or new.
* Against `offline` it **fails** `over10`, 11 → 20 of 624 attempts. Coverage
  and yield warn inside the 90% bound. 13 errors fall on offline
  abstentions. No accurate offline reading became an error over 10.
* Counts in the two tracked files agree for all three earlier models,
  including the one smoothed-noise accept by expanded v0.3. The vendored
  gates reproduce the secondary statuses published for both v0.4 variants.
* Split and pairing checks are `not_run`. Aggregates cannot show them.

This matches the recorded stop in [PAIR-RESULTS.md](../pulse/PAIR-RESULTS.md).

## Interface for a later real local evaluation

Run on an authorized private checkout only. No rental, download or upload
is involved. The audit needs one JSON file per model, all scored on the
same 624 attempts and 3,900 controls:

```json
{"windows": [{"group": "replay23", "participant": 23, "window": 0, "codec": "avi", "label": 96, "bpm": null}],
 "controls": [{"group": "replay23", "kind": "shared", "seed": 9000, "bpm": null}]}
```

* One `windows` row per group, participant, window 0–7 and codec `avi`,
  `28`, `43`. Keep abstentions and structural failures as `bpm` null.
  `label` is the contact reference in BPM and must match across encodes
  and models.
* One `controls` row per group, kind and seed. Kinds are `flat`, `white`,
  `smooth`, `shared`, `mix30`, `mix50`, `mix60`, `36`, `39`, `186`, `60`,
  `90`, `120`.
* The group `independent` is read as `replay49`, so the files written by
  [export_audit.py](../pulse/export_audit.py) serve unchanged as baselines:
  `first.json` is `single`, `offline.json` is `offline`, `prior.json` is
  `expanded`.

The candidate file adds a freeze record, written when the checkpoint is
fixed and before its replay outputs exist:

```json
{"freeze": {"model": "temporal network", "commit": "<40 hex>", "checkpoint_sha256": "<64 hex>",
            "lock": "<id from the lock mode>", "fit_participants": [1, 2, 4]},
 "windows": [], "controls": []}
```

`fit_participants` lists every rank used for fitting or selection.

```sh
umask 077
python3 temporal_audit/temporal_audit.py windows \
  --baseline single=pulse/.private/windows/first.json \
  --baseline offline=pulse/.private/windows/offline.json \
  --baseline expanded=pulse/.private/windows/prior.json \
  --candidate pulse/.private/temporal/candidate.json \
  --checkpoint pulse/.private/temporal/model.safetensors \
  --out pulse/.private/temporal/audit
python3 temporal_audit/temporal_audit.py aggregates pulse/.private/temporal/audit/public-<tag>.json
```

`--out` must lie under a `.private/` directory. `--checkpoint` is optional,
is only hashed, and must match the freeze. Three files are written:

* `report-<tag>.json` is **private**. It holds findings that name
  participants, participant sign tests and the vendored metrics with MAE.
* `public-<tag>.json` holds group counts, paired transitions, control
  counts and statuses with finding counts. It has no participant rows,
  labels, estimates or error magnitudes. It is the only file meant to be
  shared and the input of `aggregates`.
* `receipts.json` logs each scoring with the input digests.

For isolation, extract the audit at its commit and run it from there, as
for v0.4: `git archive <commit> temporal_audit pulse/v04-results.json
pulse/pair-replay.json | tar -x -C <dir>`.

## Grouped development

`development.py` applies the same locked gates to grouped FIT development,
before any replay. It takes the 28 FIT ranks in four rank-modulo folds,
224 attempts per encode, and one block of controls on seeds 0–99. Rows use
the format above with `group` set to `fold0`–`fold3` by rank modulo four,
and `development` for controls. No freeze record is needed. The baseline
is v0.4 with frozen settings and fold-specific refits. It must reproduce
the single-window counts in [pair-development.json](../pulse/pair-development.json),
which also supplies the baseline control counts. Any rank outside FIT is
refused. `--reported` compares a score log in the temporal branch's
schema with the recomputed counts and flags control kinds it left out.

```sh
python3 temporal_audit/development.py --baseline .private/dev/v04.json \
  --candidate .private/dev/temporal.json --reported .private/dev/score.log --out .private/dev/audit
```

A development result is a diagnostic. It opens neither replay nor holdout.

## v0.7 development

`v07.py` audits v0.7 on grouped FIT development against frozen
single-window v0.4, on the same 672 scheduled attempts and 1,300 controls.
It is locked by `v07.sha256`, which pins [v07-lock.json](v07-lock.json),
the evaluator, `development.py` and the temporal lock above. The SHA-256
of that manifest is the v0.7 lock id, printed by
`python3 temporal_audit/v07.py lock`. A paired file must cite it.

The input is one private file of derived outputs, schema `v07-pairs/1`.
It holds no frames, traces, features or weights:

```json
{"schema": "v07-pairs/1",
 "freeze": {"model": "v0.7", "commit": "<40 hex>", "lock": "<v0.7 lock id>",
            "start_sha256": "<64 hex or null>",
            "folds": {"fold0": {"checkpoint_sha256": "<64 hex>", "v04_sha256": "<64 hex>",
                                "fit_participants": [1, 2, 6]},
                      "fold1": {}, "fold2": {}, "fold3": {},
                      "full": {"checkpoint_sha256": "<64 hex>", "v04_sha256": "<64 hex>",
                               "fit_participants": [1, 2, 4]}}},
 "windows": [{"participant": 1, "window": 0, "codec": "avi", "label": 96, "fold": "fold1",
              "usable": true, "v04": 95, "v07": 96}],
 "controls": [{"kind": "shared", "seed": 0, "fold": "full", "v04": null, "v07": null}]}
```

* 672 `windows` rows, one per FIT rank, window and encode. `fold` names
  the rank-modulo model that produced both estimates. `usable` is false
  for a structural failure, which carries no reading. Abstention is null.
* 1,300 `controls` rows, 13 kinds on seeds 0–99, both models from the
  full refit.
* `checkpoint_sha256` is the SHA-256 of the saved v0.7 checkpoint file of
  that fold. `v04_sha256` is that of the fold's v0.4 refit, and for `full`
  must equal the frozen checkpoint in [v04.sha256](../pulse/v04.sha256).
  `fit_participants` lists every rank used to fit or select either model.
  `start_sha256` is the pretrained start, or null.

v0.7 accepts on its own. Coverage is not held fixed and is gated by the
locked 90% retention. Every check in the table above runs unchanged on
pooled FIT. Seven checks are added:

| Check | Fails when |
|---|---|
| `matched_rows` | structural failures per encode differ from 53, 53 and 48, or one carries a reading |
| `fold_provenance` | a window was not scored by its rank-modulo fold model, a model lists a participant it scores or a rank outside FIT, or the full refit omits a FIT rank. Models sharing a checkpoint share their fit lists |
| `checkpoint_provenance` | the full v0.4 refit is not the frozen checkpoint, two fold models repeat a checkpoint, a given file or start digest differs from the declaration. Warns for each checkpoint that was declared and not hashed |
| `baseline_controls` | the v0.4 control outputs do not reproduce the tracked accepts |
| `encode_yield` | within-5 readings on originals, CRF 28 or CRF 43 fall below v0.4 |
| `encode_over10` | errors over 10 BPM on originals, CRF 28 or CRF 43 exceed v0.4 |
| `paired_large` | on readings both models accept, errors over 10 BPM rise on any encode. Warns on errors over 10 on v0.4 abstentions |

```sh
python3 temporal_audit/v07.py pairs .private/v07/pairs.json \
  --checkpoint fold0=.private/v07/fold0.npz --checkpoint full=.private/v07/full.npz \
  --start-sha256 <digest from the pretraining run> --out .private/v07/audit
```

`report-<tag>.json` is private. `public-<tag>.json` holds counts only.
`receipts.json` logs each scoring. A candidate with different outputs
scored later under the same lock gets a `lock` warning. Identical outputs
from another start count as the same candidate. A pass sets `decision`
to `may_propose_replay`. Replay and the holdout stay closed either way.
Fit lists are declarations. Hashing a file shows it is the declared file,
not what it was fitted on.

### Recorded v0.7 result

Two runs of one candidate from `qxlsz/v07-blood` at fa03132, adapted from
a CPU and a GPU pretrained start, were scored under v0.7 lock `cc0c6f55…`.
Both **fail**. The decision is **stop**. Replay and the holdout stay
closed. The two runs gave the same output on all 672 attempts and 1,300
controls and are logged as one candidate. Counts are in
[v07-report.json](v07-report.json), accepted / within 5 / over 10 BPM of
224 attempts per encode.

| Encode | v0.4 | v0.7 | New accepts / withheld | Large errors on v0.4 abstentions |
|---|---:|---:|---:|---:|
| Original | 101 / 95 / 1 | 102 / 98 / 1 | 20 / 19 | 0 |
| CRF 28 | 53 / 49 / 3 | 32 / 27 / 3 | 15 / 36 | 2 |
| CRF 43 | 4 / 1 / 2 | 11 / 3 / 7 | 9 / 2 | 6 |
| Pooled | 158 / 145 / 6 | 145 / 128 / 11 | 44 / 57 | 8 |

* `noise` fails. v0.7 accepted 46 of 1,000 negative controls: white 5,
  smooth 5, shared 9, mixed 8, 7 and 8, and 4 at 36 BPM. Flat, 39 and 186
  BPM were rejected. All 300 positives were exact.
* `coverage`, `all_window_yield` and `encode_yield` fail on CRF 28, where
  accepted readings fell to 60% and within-5 readings to 55% of v0.4.
* `over10` and `improvement` fail, 6 → 11 pooled. `encode_over10` fails
  on CRF 43, 2 → 7.
* `paired_regressions` fails. One original reading v0.4 had within 5 BPM
  became an error over 10, offsetting the one large miss corrected there.
  On readings both models accept, large errors did not rise on any encode.
* Passed: v0.4 reproduced its tracked counts and control accepts, the 154
  structural failures matched and carried no reading, the fold lists
  exclude every scored participant, the full v0.4 refit is the frozen
  checkpoint, and all ten v0.7 checkpoint files and both start digests
  matched their declarations.
* The paired files cite the lock id and were written about half a minute
  before the lock commit b5003dd. The locked files were not changed after
  the id was issued, and the auditor read no output before committing.
* Fit lists and start digests are the exporter's declarations. Counts are
  single readings on 28 reused participants and say nothing about replay,
  other people or release.

## Gaps

* No candidate exporter exists. The temporal branch must write its rows in
  the format above with the same labels, timing and encodes as
  `export_audit.py`.
* The freeze record is a declaration. The audit checks its form, the lock
  id and optionally the checkpoint bytes. It cannot prove when a model was
  frozen, which ranks or seeds it saw, or data from outside these ranks.
* Rank assignment, packet counts and label alignment stay with
  `verify_pairs.py` on private data. Controls are audited as reported.
* Counts are small and correlated across windows and encodes. Single
  readings flip gates. Participant sign tests have little power.
* Gates pool the three groups. Per-group changes only warn.
* Error magnitudes, RMSE and bias are not published. Vendored MAE with
  single-window suppression stays in the private report.
* Runs locally on demand. No CI is configured.

## Prospective participant coverage audit (isolated)

`coverage_audit.py` is a standalone, stdlib-only prospective audit for
**future** matched baseline/candidate window rows. It imports nothing from
`pulse/`, edits no locked judge, lock manifest or ratchet ledger, stays
separate from stale report review and never opens replay or the holdout.

**Challenged since.** The zero-leak result below does not hold and the
guard is not recommended. See the
[challenge](#challenge-of-the-participant-coverage-audit).

```sh
python3 temporal_audit/coverage_audit.py synthetic
python3 -m unittest discover -s temporal_audit
```

For local private matched rows (`v07-pairs/1` windows or matched
`baseline`/`candidate` rows), `rows` refuses reserved holdout ranks 57–64
and requires `--out` under `.private/`:

```sh
python3 temporal_audit/coverage_audit.py rows .private/dev/pairs.json --out .private/dev/coverage
```

### Synthetic scenario and policy comparison

All nine synthetic scenarios use invented rows matched to the tracked v0.4
grouped FIT development counts (28 participants × 8 windows × 3 encodes =
672 attempts; 158 accepted / 145 within 5 / 6 over 10; 154 structural
failures). When every participant has the same number of scheduled windows,
equal-window macro-averaged coverage equals pooled window coverage
identically (`158 / 672 = 0.235119`), so both miss total participant
dropout.

| Scenario | `pooled_only` | `net_people_half` | `within5_sign_test` | `zero_total_dropout` | `effective_coverage_concentration` | `prospective_coverage_guard` |
|---|---|---|---|---|---|---|
| `unchanged_pooled_8_of_28_lost` (8/28 lost all; 158/145/6 unchanged) | pass | review | pass | fail | fail | **fail** |
| `promoted_pooled_8_of_28_lost` (8/28 lost all; 160/153/0; passes locked `v07.py`) | pass | review | pass | fail | fail | **fail** |
| `swap_churn_8_of_28` (20→20 covered; 8 lost all, 8 new) | pass | pass | pass | fail | pass | **fail** |
| `per_encode_loss_crf28` (overall 28→28; CRF 28 loses 8/28 at 53/49/3) | pass | review | pass | fail | fail | **fail** |
| `subgroup_collapse` (overall 24→23, 3/24 lost; `stratum_a` loses 3/6 = 50%) | pass | review | pass | fail | fail | **fail** (`subgroup_dropout_fail` only) |
| `sparse_baseline_jitter` (4→5 covered; CRF 43 2→1) | fail | fail | pass | fail | pass | **pass** |
| `beneficial_over10_withholding` (2 people lose sole >10 BPM error) | fail | review | pass | fail | review | **pass** |
| `benign_gains` (0 lost; +18 accepted, +24 within 5, 0 over 10) | pass | pass | pass | pass | pass | **pass** |
| `small_subgroup_disclosure` (sizes 4/8/8/8; 8/8 collapse + 2/8 loss) | fail | review | fail | fail | fail | **fail** |

Suppression policies compared on `small_subgroup_disclosure` (`k = 5`
disclosure audit checking small subgroups `n < 5`, small counts `0 < c < 5`,
unanimous/near-unanimous counts `n - c < 5` for `c > 0` and complementary
subtraction across additive subgroup partitions):

| Suppression policy | Direct/unanimous leaks | Complementary-subtraction leaks | Total leaks | Public verdict preserved |
|---|---:|---:|---:|---|
| `none` | 59 | 0 | 59 | yes |
| `single_person` (`c == 1` only) | 57 | 0 | 57 | yes |
| `primary_k5` (no secondary suppression) | 0 | 7 | 7 | yes |
| `complementary_k5` (primary + secondary) | 0 | 0 | **0** | yes (status + non-disclosing trigger codes only) |

### Research-value-loop decision record

* **Claim and gap:** Under the locked FIT development audit (`v07.py`) and
  ratchet (`ratchet.py`), pooled and per-encode window counts (and even
  equal-window macro-averaged window coverage) can stay unchanged or
  improve while 8 of 28 participants lose every reading. In synthetic
  cross-checks against the unmodified locked `v07.py`,
  `promoted_pooled_8_of_28_lost` receives `verdict: "pass"` and
  `decision: "may_propose_replay"` with `paired_regressions: "pass"` even
  though 8 of 28 participants have zero readings.
* **Closest alternative:**
  * *Directly inspected repository priors:* (1) `pulse_audit.py`
    (lines 191–192, 383–385) tracks net `people_with_output`, warning on
    any drop and failing only when `pb * 2 <= pa` (≥50% net drop); it only
    warns on 8/28 (28→20), passes 8-for-8 swap churn (20→20), fails sparse
    CRF 43 jitter (2→1) and ignores subgroups. (2) `temporal_audit.py`
    (lines 211–221, 407–416) and `pulse_audit.py` (lines 209–215) check
    `within5` participant sign tests (`worse > better`), which only warn
    (permitted under `ratchet.py` `SOFT` checks, line 61) and do not even
    warn when ≥9 other participants gain ≥1 reading. (3) `pulse_audit.py`
    (lines 56–65) suppresses only single-window MAE (`accepted == 1` or
    `matched == 1`), leaving small/unanimous participant counts and
    complementary subgroup differences exposed.
  * *Public literature context (secondary search summaries only; full PDFs
    not fetched here):* Selective classification can magnify group
    disparities under abstention (Jones et al., ICLR 2021), and tabular
    disclosure control requires primary plus complementary (secondary)
    suppression to block algebraic recovery from marginal totals (FCSM
    Statistical Policy Working Paper 22). Relative to those priors, the
    remaining contribution here is narrow and operational: a self-contained
    prospective matched-row check tailored to MirrXor's 28-participant
    multi-encode schema that separates harmful total dropout from
    over-10-only withholding, guards sparse baselines and enforces
    complementary `k = 5` suppression on public outputs.
* **Value:** Prevents a future candidate from passing pooled development
  gates by concentrating readings onto easier participants or silencing a
  subgroup, while keeping public audit outputs free of small-cell and
  differencing leaks.
* **Decisive test:** `test_coverage_audit.py` tests nine synthetic
  scenarios against six review flags and four suppression policies, plus a
  read-only cross-check against unmodified `v07.py`. What would change
  direction: (1) any benign improvement or over-10-only withholding
  triggering `prospective_coverage_guard` would require narrowing the flag;
  (2) any disclosure leak (`total_leaks > 0`) under `complementary_k5`
  would block public subgroup tables in favor of status-only output.
* **Limits:** Tested on synthetic matched rows only; no private participant
  files, recordings or stale historical reports were read or re-audited. At
  `N = 28` reused FIT participants, subgroup denominators are small (4–7),
  so `complementary_k5` hides most exact subgroup cell counts in public
  outputs while preserving the review/fail status and trigger codes. Fold
  or subgroup labels remain caller declarations. Thresholds (`90%` net
  retention, `20%` gross dropout, `50%` subgroup dropout, `k = 5`) are
  prospective proposals, not locked gates.
* **Decision and bounds:** Keep `coverage_audit.py` isolated on synthetic
  fixtures with zero edits to locked judges, lock manifests or the ratchet
  ledger. Next decision: whether a future prospective audit lock commit
  should adopt `prospective_coverage_guard` + `complementary_k5` as a
  non-retroactive check alongside the pooled gates before any new candidate
  is frozen.

## Challenge of the participant coverage audit

An independent check of `coverage_audit.py` at a922a0b on new synthetic
panels. That file, the locked judges, the ratchet rules, the evidence and
the ledger stay unchanged.

### Plan, committed before the runs

No gate had been run on a new panel when this plan was committed. One thing
was already known from reading the code: the public report of its own
`small_subgroup_disclosure` scenario gives back hidden values by
arithmetic, for example a hidden group size as 96 attempts / 24 per person.

**Question.** Should a later lock adopt `prospective_coverage_guard` as a
gate and the `complementary_k5` tables as public output?

**Rival for the tables.** The standard audit of a suppressed table solves
for the smallest and largest value each hidden cell can take given
everything published. Equal bounds mean the cell is disclosed
([FCSM Working Paper 22](https://apps.bea.gov/icsp/fcsm/assets/docs/SPWP22_rev.pdf),
2005, pages 66–67 and Recommendation 11). `audit_disclosure` instead looks
for the patterns that `apply_suppression` removes.

**Rivals for the gate**, each on the whole panel, originals and CRF 28:

* **A.** `prospective_coverage_guard` as written, folds as subgroups.
* **B.** Smallest repair. Count only people who lose every reading within
  5 BPM. Fail at 20% of the people who had one, and at least 3. Not
  evaluable below 10 such people.
* **C.** Bound from the baseline alone. Suppose each accurate baseline
  reading is withheld independently with probability 0.20. Fail at the
  smallest number of people losing every accurate reading that has
  probability at most 0.05/3 under that assumption. Not evaluable when that
  number exceeds half the people who had one.

B and C cannot pass a panel on which one of the three scopes is not
evaluable.

**Panels.** 28 people, 8 windows and 3 encodes at the tracked v0.4 counts.
Readings are spread over people by a normal score with standard deviation
0, 1, 1.5 or 2. Zero is even scatter. Published people-with-output counts
of earlier releases fit best near 1.5. 1,000 seeded panels per cell:

* *Harmless churn:* 5, 10, 20 or 35% of accepted readings per encode move
  to other usable windows. Every pooled count is unchanged. Accepted
  updates on record withheld 8% of readings on originals and 13% at CRF 28.
* *Dropout:* 4 or 8 covered people lose every reading, others gain them,
  with 10% churn. Every pooled count is unchanged.
* *Safer:* the baseline has 24 errors over 10 BPM, mostly on low-coverage
  people. The candidate withholds 90% of them and gains as many accurate
  readings, with 10% churn.
* *Clustered churn:* as harmless, with person-level rates at intraclass
  correlation 0.3. Reported, not a criterion.

**Criteria.** A gate is acceptable only if all of these hold:

1. Harmless churn up to 20% fails at most 5% of panels at every spread.
2. An 8-person dropout fails at least 90% of panels at every spread.
3. The safer candidate fails at most 5% of panels at every spread.
4. Withholding a candidate error over 10 BPM, or making a reading
   accurate, never raises the severity.
5. It never passes when at least half of the people with accurate readings
   on the whole panel or a gated encode, and at least two, lose them all.

Public tables are acceptable only if the min/max audit finds no exactly
recoverable cell that the k = 5 rule hides, on any panel.

**Decision.** If A misses a criterion, it is not recommended. If B or C
meets all five, its thresholds are recommended for private review only. If
both do, take the one that catches more 4-person dropouts. Gating would
still wait for person-level clustering measured on private rows of an
accepted update, which synthetic panels cannot supply. If none does,
abstain. If the tables miss their criterion, publish status only.

### Result

**Adopt neither.** The guard misses criteria 1, 4 and 5, and the public
tables give back hidden counts on all 17 panels tried. Publish a one-word
status only. Rule C meets all five criteria and is recommended for private
review, not as a gate. Every panel is synthetic.

| Criterion, worst of the four spreads | A, as written | B | C |
|---|---:|---:|---:|
| 1. Harmless churn up to 20%, fail rate at most 5% | **7.7%** | 1.7% | 0.3% |
| 2. 8-person dropout, fail rate at least 90% | 100% | 100% | 100% |
| 3. Safer candidate, fail rate at most 5% | 0.3% | 0% | 0% |
| 4. Improvements that raised severity, of 3,108 | **12** | 0 | 0 |
| 5. Can pass when at least half lose everything | **yes** | no | no |
| Not a criterion: 4-person dropout, fail rate | 99.4% | 15.7% | 88.7% |

* **Sparse baselines.** With 4 covered people A passes when 3 of them lose
  everything. With 5 it fails when 1 does. C fails both and B calls both
  not evaluable.
* **Wrong readings count as coverage.** Two people lose every accurate
  CRF 28 reading. If the candidate stays silent on them, A says review or
  fail. If it gives each one reading over 10 BPM off, A passes, on all 120
  panels. The unmodified v0.7 audit passes both versions on the 10 panels
  run through it, because the candidate corrects other large errors.
  B and C judge both versions alike.
* **Removing large errors can fail.** Six people have only two errors over
  10 BPM and one reading 7 BPM off per encode. Withholding all of them
  loses no accurate reading, and A fails. If each keeps one large error,
  A passes. The simulated safer candidate rarely meets this case.
* **Churn.** At 10%, near the updates on record, A fails at most 2.2% of
  harmless panels. At 5 to 20% it sends 25 to 51% of them to review or
  fail. Its failures at 20% are mostly at CRF 28, from the 90% net rule and
  a 15% limit on people losing every accurate reading. That limit is in the
  code but not in the brief above.
* **Shared blind spot.** Eight people falling from 6 accurate readings to
  1 pass A, B and C.

The tables leak because `audit_disclosure` checks only what the
suppression step removes. A reader can use the rest of the report:

| Cells recovered exactly, cumulative | Its nine scenarios | Eight new panels |
|---|---:|---:|
| Hidden by the k = 5 rule | 639 | 426 |
| Sums within one row | 126 | 89 |
| + published attempts, equal for every person | 150 | 112 |
| + effective participants and quartile means | 262 | 162 |
| + subgroup totals | 416 | 215 |
| + comparison between encodes | 434 | 231 |
| + trigger codes | 434 | 247 |
| Leaks reported by the self-audit | 0 | 0 |

* Removing effective participants, quartile means and subgroup attempts
  still leaves 193 and 118 cells recoverable.
* Status-only output loses little. The k = 5 rule hides every nonzero
  count in a group under 10 people, so four folds of 7 can only show zeros.
* Trigger codes should go too. In `sparse_baseline_jitter` one gives away
  a hidden count of 2 people that pooled counts leave open.
* The `rows` command names files after the suppressed summary, so a second
  candidate with the same public counts overwrites the first one's private
  report. With `--suppression none` it still writes a `coverage-public`
  file.

### Challenge decision record

* **Closest alternative.** For tables, the FCSM min/max audit named in the
  plan. The check here is a small version of it with interval bounds, so
  its counts are a lower bound. For gates, the negative flip rate, the
  share of samples an old model got right and a new one gets wrong
  ([Yan et al. 2021](https://arxiv.org/abs/2011.09161), equation 2). B and
  C apply that idea to people. No new method is claimed.
* **Decisive test.** In the public report of `small_subgroup_disclosure`,
  a group of 8 with three published zeros gives its hidden `lost_all` of
  8, and 96 attempts / 24 gives a hidden group size of 4. All 59 hidden
  cells come back. The brief above set the consequence itself: any leak
  blocks the tables in favor of status only. For the guard, the decisive
  pair is the wrong reading that passes where silence does not.
* **Thresholds, for private review only.** Rule C as planned: a 20%
  withholding allowance at level 0.05/3 on the whole panel, originals and
  CRF 28. On v0.4-like baselines at spread 1.5 the failing number is
  usually 4, 4 and 5 people, and ranges from 2 to 7. Compute it from the
  private v0.4 rows before the next candidate exists. A hit asks for a
  look at those people and blocks nothing.
* **Limits.** Real counts per person are private. The spread is a rough
  fit to 11 overlapping published cells. C assumes readings are withheld
  independently. At 20% churn and clustering 0.5, a check added after the
  plan, it fails 0.7 to 2.6% of harmless panels at spreads 1 to 2 and
  10.3% at even scatter. At clustering 0.7 it fails 4.3 to 6.1% and 23.1%.
  C was designed here and has had no independent check.
* **Next decision.** Whether to approve one private count: how many of the
  28 people hold the 17 FIT readings on originals and CRF 28 that v0.4
  withheld from v0.3. Independent withholding predicts 9 to 14 people and
  clustering of 0.5 predicts 3 to 8, both 5th to 95th percentile. At 8 or
  fewer, strong clustering stays possible and C stays review-only. At 9 or
  more, have someone else check C and lock it before the next candidate is
  frozen.

```sh
python3 temporal_audit/coverage_challenge.py tables
python3 temporal_audit/coverage_challenge.py all > temporal_audit/coverage-challenge.json
```

[coverage-challenge.json](coverage-challenge.json) holds every synthetic
count above and pins the audited file by SHA-256. A test fails if
`coverage_audit.py` changes, since the result describes that version only.
