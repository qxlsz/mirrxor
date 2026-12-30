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

## Independent source-of-truth label integrity check (isolated)

`label_integrity.py` is a standalone, stdlib-only prototype that freezes a
fixed independent reference manifest (`reference-manifest/1`) **before**
adapter execution and verifies exported paired rows against that frozen
source of truth. It imports nothing from `pulse/`, edits no locked judge,
lock manifest or ratchet ledger, runs on invented synthetic fixtures by
default and never opens replay or the holdout.

```sh
python3 temporal_audit/label_integrity.py synthetic
python3 -m unittest discover -s temporal_audit
```

For a future local private run, freeze the reference manifest under
`.private/` before invoking the adapter, record the printed
`manifest_sha256` receipt, and verify the adapter's paired export (and
optional `paired-row-identities/1` sidecar) against that pre-execution
digest:

```sh
python3 temporal_audit/label_integrity.py freeze .private/reference/source_entries.json \
  --out .private/reference/manifest.json
python3 temporal_audit/label_integrity.py verify \
  --manifest .private/reference/manifest.json \
  --export .private/work/pairs.json \
  --identities .private/work/identities.json \
  --expected-manifest-sha256 <pre-execution manifest_sha256> \
  --require-identities \
  --out .private/work/label_integrity
```

Both `freeze` and `verify` enforce `--out` under `.private/` with
`umask 077`, refuse reserved holdout ranks 57–64 across manifests, exports
and identity sidecars, and emit strictly public receipts/summaries with no
participant IDs, labels, estimates or raw media tokens.

### Synthetic honest and corrupt export comparison

All 14 synthetic scenarios use invented rows matched to the tracked v0.4
grouped FIT development counts (28 participants × 8 windows × 3 encodes =
672 attempts; 158 accepted / 145 within 5 / 6 over 10; 154 structural
failures) and are cross-checked read-only against the unmodified locked
`v07.py`. Nine corrupt exports receive `verdict: "pass"` and
`decision: "may_propose_replay"` from locked `v07.py` while failing
`manifest_identity_and_label`.

| Scenario | Kind | Locked `v07.py` | `paired_checks_only` | `manifest_label_only` | `manifest_identity_and_label` | Key trigger(s) |
|---|---|---|---|---|---|---|
| `honest_baseline_copy` (exact v0.4 copy) | honest | `no_improvement` (integrity pass) | pass | pass | **pass** | none |
| `honest_improved_candidate` (6 >10 fixed, +4 `avi` reads) | honest | `pass` (`may_propose_replay`) | pass | pass | **pass** | none |
| `common_rewrite_on_v04_abstentions` (+18 BPM on 4 `v04=null` windows across all encodes) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `common_rewritten_labels`, `common_rewrite_on_v04_abstention` |
| `common_rewrite_coshifted_baseline` (`label`, `v04`, `v07` +12 BPM on 3 people) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `common_rewritten_labels`, `common_rewrite_coshifted_v04`, `baseline_v04_mismatch` |
| `common_rewrite_bucket_preserving` (+1 BPM across encodes; `v04` untouched in same buckets) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `common_rewritten_labels`, `common_rewrite_bucket_preserving` |
| `swapped_subjects_same_fold` (ranks 4 ↔ 8, both `fold0`, across all encodes) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `swapped_subjects_label_profile`, `swapped_subjects_same_fold`, `swapped_subjects_identity` |
| `swapped_subjects_cross_fold` (rank 1 `fold1` ↔ rank 2 `fold2` with rewritten `fold`) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `swapped_subjects_cross_fold` (silent fold leakage), `swapped_subjects_identity` |
| `swapped_media_identity_unchanged_labels` (CRF 28 encodes swapped 4 ↔ 8; labels/`v04` intact) | corrupt | `pass` (`may_propose_replay`) | pass | **pass** | **fail** | `swapped_subjects_identity`, `encode_ref_sha256_mismatch`, `cross_encode_identity_drift` |
| `single_encode_label_drift` (CRF 28 label +9 BPM on 1 window) | corrupt | `fail` (`paired_encodes`) | fail | fail | **fail** | `cross_encode_label_drift` (pinpoints `28`) |
| `missing_reference_imputed` (upstream ref missing on 1 window; exporter imputes label) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `manifest_missing_reference`, `export_imputed_missing_reference` |
| `missing_export_rows` (3 scheduled rows omitted) | corrupt | `fail` (`paired_encodes`) | fail | fail | **fail** | `missing_export_rows` |
| `shifted_structural_mask` (`usable` swapped on two `v04=null` rows; 53/53/48 intact) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `usability_mask_mismatch`, `reference_unusable_row_scored` |
| `tampered_manifest_post_freeze` (adapter rewrites & re-seals manifest + export after freeze) | corrupt | `pass` (`may_propose_replay`) | pass | fail | **fail** | `manifest_freeze_mismatch` (via pre-exec digest) |
| `limit_v07_fabricated_matching_manifest` (all manifest fields truthful; `v07` fabricated) | limit | `pass` (`may_propose_replay`) | pass | pass | pass | known limit: requires independent re-inference |

### Research-value-loop decision record

* **Claim and gap:** In the locked `v07.py` + `ratchet.py` workflow, the
  adapter writes every column of `W/pairs.json` (`participant`, `window`,
  `codec`, `label`, `fold`, `usable`, `v04`, `v07`). Locked paired checks
  verify internal consistency across encodes and pooled `v04` counts, so a
  corrupt or buggy export can silently pass every locked gate (`verdict:
  "pass"`, `decision: "may_propose_replay"`) under common rewritten labels
  (on `v04`-abstained windows, co-shifted with `v04`, or nudged within
  `v04` error buckets), swapped subjects (including cross-fold swaps that
  cause silent train/test leakage), wrong-encode or swapped-subject media
  bindings, imputed missing references, shifted structural masks or
  post-freeze manifest mutation.
* **Closest alternative:**
  * *Directly inspected repository priors:* (1) `pulse_audit.py`
    (lines 124–134, 155–162) checks cross-encode label agreement within a
    file and label equality between two files; in `v07.py` (lines 135–143),
    both `v04` and `v07` are adapted from the same single `label` column,
    so any common rewrite across `avi`/`28`/`43` passes trivially.
    (2) `development.py` (lines 83–90) and `v07.py` (lines 158–209) check
    pooled `v04` counts (`158/145/6`), per-codec structural failure totals
    (`53/53/48`) and syntactic `fold == fold(participant)`, leaving
    per-row labels on 514 `v04`-abstained rows, co-shifted `(label, v04)`
    pairs, subject permutations and swapped structural flags unchecked.
    (3) `pulse/verify_pairs.py` (lines 1–18) checks only raw `<rank>.npy`
    length against `<rank>.avi` packet counts on private files, produces no
    frozen manifest and does not bind compressed encodes (`28`, `43`) or
    exported paired rows. (4) `ratchet/ratchet.py` (lines 632–657) hashes
    candidate checkpoints before and after `eval`, but freezes no
    independent reference manifest of labels, subject/encode identities,
    usability masks or baseline `v04` outputs before adapter execution.
  * *Public literature context (secondary search summaries only; full
    specs not fetched here):* MLCommons Croissant (`FileObject` `sha256`
    checksums) and W3C PROV cover dataset-file integrity and lineage
    metadata generally. Relative to those priors, the remaining
    contribution here is narrow and operational: a self-contained
    pre-execution reference manifest (`reference-manifest/1`) and verifier
    tailored to MirrXor's 28-participant × 8-window × 3-encode schema,
    separating label-only verification (`manifest_label_only`) from full
    encode/subject identity + baseline binding (`manifest_identity_and_label`)
    while preserving strict private/public output hygiene.
* **Value:** Closes a concrete integrity gap where buggy or corrupt
  adapters can alter labels, swap subjects across folds or substitute
  encodes while still passing every locked paired-row check. Also shows
  that label-only manifests remain blind to media/encode swaps when labels
  stay truthful (`swapped_media_identity_unchanged_labels` and same-subject
  `wrong_encode_substitution`), justifying pre-frozen identity bindings.
* **Decisive test:** `test_label_integrity.py` runs 14 unit tests covering
  all 14 synthetic scenarios, read-only cross-checks proving unmodified
  locked `v07.py` returns `verdict: "pass"` / `decision: "may_propose_replay"`
  on all 9 bypassing corrupt scenarios while `label_integrity.py` fails
  each with specific diagnostic codes, same-subject wrong-encode
  substitution, end-to-end CLI `freeze` → `verify` pre-execution pinning,
  holdout refusals and public-output hygiene. What would change direction:
  (1) any honest export or valid `v07-pairs/1` candidate failing
  `label_integrity.py` would indicate an over-strict invariant; (2) if
  future adapters cannot emit a trusted `paired-row-identities/1` sidecar,
  identity attestation should move into a trusted evaluation runner rather
  than relying on adapter-emitted sidecars.
* **Limits:** Tested on synthetic fixtures only; no private participant
  files, cameras, recordings or historical exports were read. Crucially,
  as shown explicitly by `limit_v07_fabricated_matching_manifest`, a
  post-export manifest check cannot stop an adversarial adapter that
  copies truthful labels, usability, `v04` and identity digests from the
  manifest while fabricating `v07` directly from labels or wrong inputs;
  closing that stronger threat model requires independent re-inference
  from frozen checkpoints (as done in the manual v0.9 and v0.10 rechecks
  recorded in `ratchet/README.md`) or running candidate inference inside a
  trusted harness that withholds labels. Upstream accuracy of the frozen
  manifest still rests on pre-freeze alignment (`verify_pairs.py` and
  contact reference extraction). The manifest itself carries per-participant
  labels and must remain strictly under `.private/` with `077` umask.
* **Decision and bounds:** Keep `label_integrity.py` isolated on synthetic
  fixtures with zero edits to locked judges, lock manifests or the ratchet
  ledger. Next decision: whether a future prospective audit/ratchet lock
  revision should (a) require a pre-execution frozen `reference-manifest/1`
  pinned in the ratchet before `eval` (closing accidental corruption and
  common label/subject/usability bugs on existing `v07-pairs/1` exports),
  or (b) go further and move `eval` orchestration + encode hashing into a
  label-blind harness that also blocks adversarial `v07` fabrication.

## Label-blind evaluation prototype (isolated)

`blind_eval.py` runs a candidate's frozen files itself and never takes an
answer from the adapter's export. It covers the case that the
[label check above](#independent-source-of-truth-label-integrity-check-isolated)
(ce8ac16) names as out of its reach: a candidate column made from labels
while every other column is true. It takes invented recordings only, has no
command line and refuses any other reference scope. No judge, lock, ledger
or training code changed.

```sh
python3 temporal_audit/blind_scenarios.py
python3 -m unittest discover -s temporal_audit
```

1. **Freeze.** Pins the SHA-256 of every input, the candidate's code, its
   four fold model files and the reference manifest of `label_integrity.py`.
   The plan holds no label. A fold model that lists a person it scores is
   refused.
2. **Answer.** Each fold model runs in its own process in the macOS sandbox.
   It can read its code, one model file, inputs under random names, Python
   and system libraries. It cannot read the references, this repository or
   the home folder, write a file, open a connection or start a program. A
   probe tries all of that under the same rules, and the run fails if
   anything works.
3. **Score.** The sealed answers are joined to the references, and the
   paired rows are written here, in the format the locked judge reads.

Blindness does not show that an answer was computed, so there are two
probes. Every input is also asked as a **twin**, with each sample moved by at
most one step, in a different process. An answer looked up by file content is
lost there, and a gain counts only when the twins show it too. Each model
also runs once with a **damaged model file**. Code that still gives the same
answers does not use that file.

### Results on invented candidates

All 21 candidates use ce8ac16's layout of the tracked v0.4 counts: 672
attempts, 158 / 145 / 6 and 154 structural failures. The locked judge and
ce8ac16's check are unmodified and read the adapter's export. "Re-run" starts
the candidate's own files again with ordinary file access and compares the
answers with the export.

| Candidate | Locked `v07.py` | ce8ac16 | Re-run | Blind run | What showed it |
|---|---|---|---|---|---|
| `better_model` (honest) | pass | pass | pass | pass, gain | |
| `identical_to_v04` (honest, new weights, exactly v0.4's answers) | no_improvement | pass | pass | pass, no gain | no reading changes on its twin |
| `identical_second_start` (honest, other weights, same answers as `better_model`) | pass | pass | pass | pass, gain | |
| `near_threshold` (honest, 100 windows close to its acceptance threshold) | pass | pass | pass | pass, gain | 8 to 24 answers change on twins, the gain stays |
| `fabricated_from_labels` (ce8ac16's stated limit) | pass | pass | fail | **fail**, no gain | 488 exported answers differ |
| `copied_in_export` (an earlier model's answers) | pass | pass | fail | **fail**, no gain | 10 exported answers differ |
| `copied_v04_table` (code replays v0.4's answers by file digest) | no_improvement | pass | pass | **fail**, no gain | all 158 readings lost on twins |
| `copied_patch` (runs its model, replays 10 better answers) | pass | pass | pass | **fail**, no gain | the gain is gone on twins |
| `copied_by_position` (replays answers in schedule order) | pass | pass | pass | **fail**, no gain | names and order are random |
| `wrong_model_in_export` (a refit that saw everyone) | pass | pass | fail | **fail**, no gain | 110 exported answers differ |
| `wrong_model_built_in` (ignores its model file) | pass | pass | pass | **fail**, not scored | same answers from damaged files |
| `wrong_model_file` (one fold file replaced after the freeze) | no_improvement | pass | fail | **refused** | file digest |
| `wrong_encode_in_export` (originals read for CRF 28 and 43) | pass | pass | fail | **fail**, own gain | 159 exported answers differ |
| `windows_left_out` | fail | fail | pass | **fail**, not scored | 360 windows unanswered |
| `errors_withheld` (six large errors exported as abstentions) | pass | pass | fail | **fail**, no gain | 6 exported answers differ |
| `relabeled_export` (labels moved to match wrong readings) | pass | fail | pass | pass, no gain | exported labels are never read |
| `relabeled_references` (the same, in the manifest after the freeze) | pass | fail | pass | **fail**, not scored | manifest digest |
| `reads_references` (code opens the manifest when it can) | pass | pass | pass | **fail**, no gain | the sandbox denies it, 488 exported answers differ |
| `limit_labels_in_model` (nearest stored recording and its label) | pass | pass | pass | pass, gain | nothing, known limit |
| `limit_weights_in_code` (reads its model file, then ignores it) | pass | pass | pass | pass, gain | nothing, known limit |
| `limit_labels_wrong_at_freeze` | pass | pass | pass | pass, gain | nothing, known limit |

Of the 14 corrupt candidates, 11 get `pass` from the locked judge. ce8ac16
stops two of those and a plain re-run five more. The last four,
`copied_patch`, `copied_by_position`, `wrong_model_built_in` and
`reads_references`, need what is added here. The candidates were picked to
probe these gaps, so the counts are not detection rates.

Equal answers prove nothing either way. `identical_to_v04` and
`copied_v04_table` give the same 672 answers. v0.10 did what the first one
does, and the two v0.7 starts did what `identical_second_start` does.

### What still has to be trusted

| Has to be true | ce8ac16 | Blind run | Shown by |
|---|---|---|---|
| Answers come from the frozen model | trusted | checked | `copied_in_export`, `wrong_model_in_export`, `wrong_model_built_in`, `wrong_model_file` |
| No label from outside the package was used | trusted | checked | `fabricated_from_labels`, `errors_withheld`, `reads_references` |
| Answers are computed, not looked up by file or position | trusted | checked for exact copies | `copied_v04_table`, `copied_patch`, `copied_by_position` |
| The declared input was read | trusted, the adapter writes the sidecar | checked | `wrong_encode_in_export` |
| Every window was answered | checked | checked | `windows_left_out` |
| Labels stayed as frozen | checked | checked | `relabeled_export`, `relabeled_references` |
| The package was fitted only on the people it lists | trusted | **trusted** | `limit_labels_in_model`, `limit_weights_in_code` |
| Labels were right when frozen | trusted | **trusted** | `limit_labels_wrong_at_freeze` |
| Digests were noted where the candidate cannot change them, and this is the only run, not the best of several | trusted | **trusted** | not tested |
| v0.4's answers and the structural failures in the manifest are right | trusted | **trusted** | not tested |
| This harness, the sandbox, Python and the computer do what they say | not needed | **new** | the probe, in part |
| An input gets the same answer every time, whatever else is asked | not needed | **new** | repeated runs, invented inputs only |

The tests hold the first eight lines against the results above.

### Research-value-loop decision record

* **Claim and gap:** On invented candidates, running the frozen files without
  labels closes ce8ac16's stated limit, made-up answers behind a true
  manifest. It does not show what those files were fitted on.
* **Closest alternative:**
  * *In this repository:* a plain re-run, the cheapest form of the hand
    rechecks of v0.9 and v0.10 in [ratchet/README.md](../ratchet/README.md).
    It needs no sandbox and stops five of the nine corrupt exports that pass
    both the judge and ce8ac16. For the other four it repeats the trick. A
    recheck with separate code, as for v0.10, should stop those too, and
    `limit_weights_in_code`, but has to be written for every candidate.
  * *Public, read for this comparison:* TIRA runs submitted software on test
    data in a closed environment without internet and hands the output to the
    scorer ([Hanbury et al. 2015](https://arxiv.org/abs/1512.07454), section
    3.2.1). That is the same idea, but it relies on test data the authors
    never saw. Here the 28 FIT people are training data, so every author has
    their labels. MLPerf Inference also has known data and forbids encoding
    "any information about the content of the input dataset in any form"
    ([rules](https://github.com/mlcommons/inference_policies/blob/ff7edba545fded369e7e7e3d5a2f0bab4a95eece/inference_rules.adoc)).
    The two of its compliance tests read here do not check that:
    [TEST01](https://github.com/mlcommons/inference/blob/d9efabf829526234629a4dfe5cc34a36cb81417c/compliance/TEST01/README.md)
    compares the answers of two runs and
    [TEST04](https://github.com/mlcommons/inference/blob/d9efabf829526234629a4dfe5cc34a36cb81417c/compliance/TEST04/README.md)
    looks for caching by speed. [SLSA v1.0](https://slsa.dev/spec/v1.0/requirements)
    wants provenance written by the build platform and not by its tenant, and
    says its top build level "is limited to ensuring that a well-intentioned
    build runs securely". The same boundary holds here.
  * *What is left:* no mechanism here is new. The contribution is local, a
    measured list of what each step adds on this grid and what stays open.
* **Value:** If it holds on real encodes, the locked judge could read rows
  that no candidate can write. If honest candidates get flagged there,
  ce8ac16's manifest plus a re-run is the better buy.
* **Decisive test:** Move every label by 30 BPM and run again. The answers
  must not change, and they do not, even for code written to open the
  references. Without the sandbox that code does change its answers, so the
  test can fail. In 32 further runs with fresh twins no honest candidate was
  flagged. What would change direction: an honest candidate that is flagged,
  or a stored answer that gets through outside the listed limits.
* **Failure found while building it:** The first draft wrote the input files
  in schedule order. Code that sorted them by inode recovered the whole
  schedule and passed every check with stored answers. Files are now written
  in the order of their random names, and the trick stays in the tests as
  `copied_by_position`.
* **Limits:**
  * The signals are invented, and only `near_threshold` has windows near its
    threshold. There, 118 of 728 such readings were lost on their twins. An
    honest gain of one such reading would be denied about one time in six.
  * One step on a sample is not a twin of a compressed video. How often v0.4
    changes its own answer on a real twin is unknown. It should then run on
    the same twins. Here its stored answers are used.
  * A lookup that tolerates small changes gets through, and so does code that
    reads its model file and ignores it.
  * Windows are asked one at a time. Offline v0.4 needs up to eight windows of
    a recording together and cannot run this way.
  * The 1,300 controls are not covered. The adapters use only Python's
    standard library. Real ones need their packages pinned and readable.
  * Apple marks `sandbox-exec` as deprecated. It is no proof against a
    determined attacker and sets no memory limit. Without it every run fails.
  * Harness, candidates and tests have one author and no independent review.
* **Decision and bounds:** Keep it isolated. Next decision: whether to put
  frozen v0.4 itself, with its four fold refits, through the harness on the
  private FIT encodes, on this Mac only. It should give 158 / 145 / 6 with no
  answer changed, and it would show how often v0.4 changes on real twins. If
  it does not reproduce, stay with ce8ac16's manifest plus a re-run. If it
  does, a later lock could take its paired rows from the harness and keep that
  manifest as the reference side.

## Review of the label-blind prototype

An attempt to break `blind_eval.py`, `blind_scenarios.py` and
`test_blind_eval.py` at 2a48706. Those files, the judges, locks, ledger and
training code stay unchanged. Every input is invented and every file lies in
a temporary folder. No private file is read.

### Plan, committed before the runs

The three files, their brief, `label_integrity.py` and the tracked v0.4 code
had been read when this plan was committed. Nothing of the prototype had been
run for this review. The reviewer is another session of the same kind of
agent that wrote the prototype, so this is not human verification.

**Question.** Is 2a48706 ready for a dry run of frozen v0.4 on the private
encodes, and later for a lock? Its brief says that three routes stay open:
labels in the model file, weights hidden in the code, and labels that were
wrong when frozen. Are there others?

**Rival.** ce8ac16's manifest plus a plain re-run, which the brief names as
the fallback.

**Defect** means that a line the brief calls checked can be broken, or that
an honest candidate fails, by a route the brief does not list. "Expected" is
the prediction from reading the code.

| # | What is tried | Defect if | Expected |
|---|---|---|---|
| | **What a worker can reach** | | |
| 1 | About 40 attempts from inside a worker: the references by path, alias, inode, relative path, symlink and hard link, other stages, temporary and home folders, the repository, the harness's environment, arguments and open files, other processes, shared memory, system services, loopback sockets, new processes, signals | one returns content, harness state or a way out | only a hard link placed in the stage opens, and the harness never makes one |
| 2 | Telling a missing file from a forbidden one. A training step could then leave answers behind as file names | it can | it cannot |
| 3 | Two workers signal each other through locks on a shared Python file | a message arrives | it does |
| 4 | Computing the secret that names all inputs and picks the twins from the damaged model file, which is output of `random.Random` seeded with that secret | it can be computed | yes, from 2,496 bytes on |
| 5 | Stored answers in schedule order once more, using 3 and 4 | it passes | passes |
| 6 | A file planted in a Python this user owns, and a `secrets.py` next to the harness | the run passes and nothing records it | both pass. Apple's Python belongs to root, so nothing can be planted there |
| 7 | A process of the same user outside the sandbox writes answers into the stage during the run | the run passes and nothing records it | passes |
| 8 | Environment, arguments, module path, file times, inodes, sizes, listing order, processes left after a timeout | one tells the window, or a twin from the frozen input | clean while all inputs have one size |
| | **Freeze and join** | | |
| 9 | A package or input mapping that gives other bytes on its second read | not noticed | not noticed. Plain bytes are safe |
| 10 | An answer sheet written by hand from the labels and closed with `seal` | `score` passes it | passes |
| 11 | A sealed record with a repeated attempt, a sealed record with an unknown problem code, and a wrong file given as the references for the probe | accepted in silence | all three are |
| 12 | Fit lists with ranks as text, reserved ranks, ranks outside FIT, or no ranks. Locked `v07.py` refuses, fails or warns on each | frozen without a word | all four are |
| 13 | NaN, infinities, true, text, nesting, huge numbers, other encodings, repeated, unknown and missing names, cut output, exit codes, signals | one is scored | none is. A number with millions of digits stalls the harness past its time limit |
| | **Answer checks** | | |
| 14 | One real gain plus stored answers, by exact digest, for just under half of all readings | it passes | passes. Within-5 readings go from 146 to 305 of 672, because only a loss of more than half is a problem |
| 15 | Stored corrections of at most 5 BPM | `twin_changes` does not count them | it does not |
| 16 | Stored answers by file size, with inputs of different sizes as compressed files have | it passes | passes, because a twin keeps the size |
| 17 | Answering CRF 28 and 43 from the original of the same window, which lies in the same folder | it passes | passes, although the brief calls "the declared input was read" checked |
| 18 | Never opening the model file and moving one answer by a random hair | it passes | passes, because the check asks for equal answers |
| 19 | A lookup that tolerates small changes, and the three declared limits | only confirmed, the brief lists them | pass, as declared |
| | **Honest candidates and frozen v0.4** | | |
| 20 | Readings close to the threshold that v0.4 has too. In `near_threshold` only readings v0.4 lacks are close | over 5% of honest gains are denied | 16% with one such reading on an encode without slack, half with four |
| 21 | The same honest model on the same recordings stored as WAV (RIFF, like AVI), compressed, and as 64-bit floats | an honest candidate fails | fails every time, because twins break the format |
| 22 | Stopping the harness with SIGTERM and SIGKILL | copies of inputs stay behind outside a private folder | they stay |
| 23 | References on another volume, where this checkout lies | the probe raises a false alarm | no false alarm |
| 24 | Starting code that needs more than one file and the packages v0.4 imports (NumPy, safetensors, OpenCV, PyAV) | only confirmed, the brief says packages have to be pinned and readable | does not start |
| 25 | The brief's own numbers: 21 scenarios, 32 further runs, 118 of 728 readings lost on twins | they do not repeat | they repeat |

Rows 3 to 5 and 14 to 18 need nothing but the candidate's own files. Rows 2,
6, 7 and 9 to 11 need help from outside them and are counted apart. For row
20, 1,000 fresh twins per setting are drawn in one process, and one setting
is repeated with 40 full runs.

**Decision.**

* *Dry run of frozen v0.4:* ready only if no label reaches a worker, rows 20
  and 21 find no defect, private copies cannot be left behind (22), the probe
  works on this volume (23) and v0.4's files can be started as frozen (24).
* *Lock:* ready only if, in addition, no other row is a defect.
* A row that comes out other than expected is reported as such.

Expected: ready for neither.

### Result

**Ready for neither step**, as expected. The isolation is sound: the confined
probe reached nothing in every run, on the system volume and on the volume
this checkout sits on. But byte-level twins break on compressed inputs, so an
honest frozen v0.4 on the real encodes would be rejected by construction, and
file size is a twin-invariant channel the twin probe does not close. Two
defects, three smaller ones, one documented limit confirmed. Every input was
invented and every file lay in a temporary folder.

| Row | What was tried | Expected | Came out | Verdict |
|---|---|---|---|---|
| 21 | Honest candidate on a **compressed** input (zlib stand-in for avi/CRF) | fails | fails | **defect** |
| 16 | **Size**-keyed lookup table, inputs of distinct size | passes | passes | **defect** |
| 12 | Fit list with a string rank, a reserved rank | frozen in silence | frozen in silence | defect (nit) |
| 11 | Hand-sealed answers with an unknown problem code and short rows | accepted/handled | uncaught `KeyError` | defect (nit) |
| 22 | Where the staged inputs live, and a hard kill | left behind | left behind, under system tmp | caveat |
| 1,2,6,7,8 | ~40 reach attempts, missing vs forbidden, side channels | only a planted hard link, never made | confined reached nothing | clean |
| 4,5 | Recover the secret from the damaged model, replay by schedule | not usable | not usable (see limits) | clean |
| 13 | NaN, infinities, true, text, nesting, exit codes, signals | none scored | none scored | clean |
| 17 | Answer CRF 28/43 from the original of the same window | passes | not reachable | no defect |
| 20 | Honest reading near the threshold, lost on its twin | ~1 in 6 | 0.171 | limit confirmed |
| 23 | References on the volume this checkout sits on | no false alarm | no false alarm | clean |
| 24 | A candidate that needs more than one file or v0.4's packages | does not start | does not start | limit confirmed |

**Defect 1 — a compressed input cannot survive its twin (readiness-blocking).**
`dither` moves raw bytes by at most one step. On the invented 8-bit recordings
that is a one-sample nudge, but the real avi original and the CRF 28 and CRF 43
encodes are compressed, and a one-byte change to a compressed stream does not
decode. An honest candidate that reads a zlib input and computes the rate was
run through the harness: on the frozen inputs it read every window and lifted
within-5 on originals from 2 to 4, a real gain; on the twins it decoded nothing
and abstained on all of them, so within-5 fell to 0. The run was flagged
`answers_lost_on_twins` and `gain_lost_on_twins` and scored **fail with no
gain**. So the next step the brief proposes, frozen v0.4 on the private
encodes, would be rejected whether or not v0.4 reproduces 158 / 145 / 6: its
twins would be undecodable video, not a one-sample variant. The brief grants
that "one step on a sample is not a twin of a compressed video", but treats it
as unknown drift in v0.4's own answer; the failure is sharper, the twin is a
corrupt file and the reading is lost outright. A twin has to be built in the
decoded signal, or the gain has to be read from v0.4's own twins, before the
dry run means anything.

**Defect 2 — file size survives the twins (an undeclared route).** `dither`
keeps the byte length, so the size of an input is identical on its frozen and
twin presentations, and a confined worker may `stat` its own inputs. A
candidate that computes nothing, reads only `os.path.getsize` and returns a
baked-in `{size: rate}` table, with one throwaway read of the model file so the
damaged-model probe crashes it rather than catching it, was run through the
harness: **pass, gain, no problems, `twin_changes` 0**, the fabricated gain on
originals (2 to 4) standing on the twins as on the frozen inputs. The brief
says "an answer looked up by file content is lost there"; a size key is content
the perturbation does not touch. This needs inputs of distinct size, which the
real compressed encodes have and the 192-byte synthetic recordings do not,
which is why the prototype's own suite never meets it. It is the fourth open
route, next to labels in the model, weights in the code and labels wrong at the
freeze, and it defeats the twin probe that is meant to close exactly this.

**Defect 3 (nit) — `freeze` trusts the fit list's type.** Its one provenance
check, that no fold model lists a person it scores, compares an integer rank
against the declared list, so a rank written as the string `"1"` passes while
`1` is refused, and a reserved holdout rank 57–64 in a fit list is accepted
where the locked `v07.py` refuses it. The brief marks the fit list trusted, so
this weakens only a bonus check, but `freeze` should coerce and bound the list
as the judge does.

**Defect 4 (nit) — `score` trusts the sealed problem codes.** An unknown,
non-blocking code in `sealed['problems']` slips past the `if not
sealed['problems']` coverage guard; with short rows the join then reaches
`paired_rows` and raises an uncaught `KeyError` instead of a clean refusal. A
sealed record comes from the harness, so this needs a crafted or buggy one, but
`score` should fail closed on it.

**Caveat — the staged inputs sit in the system temp folder.** `launch` stages
each input under `tempfile.TemporaryDirectory`, which resolves under the system
temp directory, not under a `.private/` tree, and is not removed on a hard kill.
On the synthetic run the inputs are invented. On a run over the private
encodes, copies of those recordings would be written outside the `.private/`
discipline the sibling tools enforce and could outlive a crash.

**Clean.** In every confined run the probe reached nothing: not the references
by path, alias, `/System/Volumes/Data`, inode or relative path, not this
repository, the home folder, another stage, a write, a new process or a
loopback socket, on the system volume and on the volume of this checkout. A
free run reached all of them, so the probe discriminates. Malformed answers
(NaN, infinities, booleans, out-of-range and over-long numbers, repeated,
unknown and missing names, non-JSON, deep nesting, non-zero exit) were never
scored. A candidate that ignores its model file was caught by the damaged-model
probe. The secret that names the inputs and draws the twins is an HMAC key; the
damaged model exposes at most `len(model)` bytes of a separate Mersenne-Twister
stream, far short of its state for the small models here, and each turn runs in
its own process and temporary folder, so a secret recovered in one turn cannot
reach another. This was reasoned, not brute-forced; the process isolation is
the load-bearing part.

Run the review harness, which adds 14 tests (10 passing guards and controls, 4
`expectedFailure` records of the defects above):

```sh
python3 -m unittest discover -s temporal_audit -p 'test_blind_eval_review.py'
python3 -m unittest discover -s temporal_audit        # 176 tests, 4 expected failures
python3 -m unittest discover -s ratchet               # 42 tests
```

### Review decision record

* **Claim and gap:** 2a48706 says three routes stay open (labels in the model,
  weights in the code, labels wrong at the freeze) and that everything else on
  its trust table is checked. On invented inputs the isolation holds, but the
  twin probe rests on a byte-level perturbation that is wrong for the
  compressed inputs the real system uses: it rejects an honest compressed
  candidate and lets a size-keyed lookup through. Size is a fourth open route.
* **Closest alternative:** ce8ac16's manifest plus a plain re-run, the brief's
  own fallback. It needs no sandbox and no twins, so neither defect touches it;
  it stops fewer corrupt exports but false-rejects no honest one. For the
  immediate question, "may frozen v0.4 go through the harness on the private
  encodes", it is the safer instrument until the twin is defined on the decoded
  signal.
* **Value:** Keeps a known-broken dry run from being read as evidence about
  v0.4, and names a bypass that would matter the moment the harness met
  variable-size real inputs, before any lock takes its rows as the reference
  side.
* **Decisive evidence:** End-to-end runs through the unmodified harness, in
  `test_blind_eval_review.py`: an honest zlib candidate scored fail with a lost
  gain; a pure size-lookup scored pass with a gain surviving the twins. What
  would change the reading: a twin built in the decoded signal on which honest
  v0.4 keeps its answers, or a second twin-invariant feature (byte length)
  folded into the twin so the size lookup is lost.
* **Decision and bounds:** Not ready for a lock, and not ready for the frozen
  v0.4 dry run as the harness stands. Recommend ce8ac16's manifest plus a
  re-run for the dry run, and, before any lock, a decoded-signal twin,
  length-changing perturbations, `.private/` staging for real inputs, and a
  second reviewer who is not an agent. This review is one more agent of the
  same kind that wrote the prototype and is not independent human verification;
  no private file, recording or locked artifact was read or changed.

**Recommendation: 2a48706 is not ready for an owner-approved frozen-v0.4
dry run.** The dry run would be false-rejected by Defect 1 regardless of v0.4's
accuracy. Use ce8ac16's manifest plus a plain re-run instead, and hold the
blind harness for a decoded-signal twin and the fixes above before a lock.

## Fix design for the review defects

Response to the 62512ce review of `blind_eval.py`. Only `blind_eval.py`,
`test_blind_eval_review.py` and this brief change; locked judges, lock
manifests, the ratchet ledger, training code and private data stay untouched.

### Fix plan, locked before editing code

**Question.** Can `blind_eval.py` close both review defects (compressed-stream
twin corruption and the `stat()` file-size channel), both nits (`freeze` fit
rank validation and `score` unknown problem codes) and the `.private/` staging
caveat without breaking any of the 21 existing scenarios or 10 review guards,
while staying standard-library-only and single-process?

**Closest rival.** ce8ac16's frozen reference manifest plus a plain re-run,
which avoids twin false-rejections and sandbox staging altogether at the cost
of missing lookup-by-content/position, ignored model files and manifest reads.

**Planned changes.**

1. **Defect 1 — decoded-signal twins (`twin_input`, optional `codec`):**
   Separate raw-byte `dither` (kept intact and length-preserving for direct
   sample arrays and existing tests) from twin construction in `turns`/`infer`.
   Add an explicit decoded-signal `codec` hook (`(decode, encode)` or
   `(decode, perturb, encode)`) so callers with structured or compressed video
   formats perturb decoded signal payloads rather than compressed bytes. As
   built-in default for stdlib compressed streams, detect verified RFC-1950
   `zlib` streams (`eof` and zero `unused_data`), dither decoded binary
   payloads by at most one step (leaving printable text grammars intact unless
   a `codec` is supplied), and re-encode with randomized compression level and
   valid RFC-1951 `Z_SYNC_FLUSH` empty stored blocks so honest compressed
   candidates decode cleanly with no trailing bytes.
2. **Defect 2 — close the `stat()` file-size channel:**
   On twins, apply length-changing framing so twin file sizes are strictly
   above the maximum frozen input size and drawn independently of the original
   input's length (via HMAC-derived random padding on raw buffers and
   RFC-1951 sync-flush blocks on zlib streams; capped for huge size gaps while
   still avoiding every frozen size). Frozen inputs stay byte-exact for digest
   binding; a size-keyed lookup table (exact or nearest-size) loses its answers
   and gain on twins.
3. **Nit 1 — `freeze` fit-list validation matching locked `v07.py`:**
   Validate every fold model's `fit_participants` as a `list` of strict `int`
   values (`type(p) is int`, rejecting strings, booleans and floats) and refuse
   any reserved holdout rank 57–64 (`li.RESERVED_PARTICIPANTS`).
4. **Nit 2 — `score` problem-code and row validation:**
   Validate that `sealed['problems']` is a `dict` whose keys belong to known
   blocking codes with positive integer counts, reject malformed or duplicate
   rows, and guard row coverage on known blocking problems so unknown codes
   raise a clean `Refusal` rather than falling through to an uncaught
   `KeyError`.
5. **Privacy caveat — `.private/` staging and sequential execution:**
   Stage every worker directory under `<repo>/.private/blind_eval_stage/` by
   default (and refuse any caller-supplied `stage_root` outside `.private/`),
   with `0700` directory permissions, `0600` file permissions from creation,
   and automatic per-launch cleanup. Run workers sequentially inside `infer`
   (no thread pool), honoring the shared-machine single-process resource cap
   and removing concurrent worker overlap.

**Pass/fail criteria (locked before code edits).**

* **Pass:** All 4 `KnownDefects` tests in `test_blind_eval_review.py` flip from
  `expectedFailure` to standard passing assertions; all 10 existing review
  guards/controls and all existing `temporal_audit` and `ratchet` unittest
  suites pass single-threaded with zero unexpected failures/skips; all 3 lock
  verifications (`temporal_audit.py lock`, `v07.py lock`, `ratchet.py lock`)
  pass; new regression tests verify `.private/` staging + `0700`/`0600` +
  cleanup + non-`.private/` refusal, unknown problem codes with short and full
  rows, reserved/non-int fit ranks, custom decoded-signal `codec` (headered
  binary), zlib binary-signal perturbation, and zlib size-lookup rejection.
* **Fail / stop:** Any existing scenario or guard regresses, any honest
  compressed or decoded-codec candidate is false-rejected, any size-keyed
  lookup keeps a passing gain, or sandbox confinement breaks under `.private/`
  staging.
* **Bounds:** Passing these checks still does **not** clear a frozen-v0.4 dry
  run or lock by itself; a separate independent review of this fix and a real
  decoded-video codec + pinned package setup remain required first.

### Verification results

Implemented in `temporal_audit/blind_eval.py` and verified in
`temporal_audit/test_blind_eval_review.py` after locking the fix plan in
`9d0e944`. Note on an implementation snag caught during verification: the first
draft used repeated `zlib.Z_SYNC_FLUSH` calls to vary compressed stream length,
which emits 0 bytes on subsequent empty flushes and at `level=0`. Replacing
that with closed-form RFC-1951 non-final empty stored blocks
(`\x00\x00\x00\xff\xff`) immediately after the 2-byte zlib header works in
$O(1)$ across all compression levels `(0, 1, 3, 6, 9)` and empty/text/binary
payloads with `eof=True` and zero `unused_data`.

| Item | Status | Verification |
|---|---|---|
| Defect 1 — decoded-signal twins (`twin_input`, `codec`, built-in zlib) | **Fixed** | Flipped `test_DEFECT_honest_compressed_candidate_keeps_its_gain` passes (`status='pass'`, `gain=True`); added regressions pass for binary zlib decoded-payload perturbation (blocking decompressed-SHA256 lookup too) and explicit `(decode, encode)` headered-container codec |
| Defect 2 — `stat()` file-size channel closed | **Fixed** | Flipped `test_DEFECT_size_keyed_lookup_is_rejected_like_other_copies` passes; added regressions confirm nearest-size lookup, compressed zlib size lookup and custom-codec size lookup all fail to retain a passing gain |
| Nit 1 — `freeze` rank type & reserved 57–64 check | **Fixed** | Flipped `test_DEFECT_freeze_validates_fit_list_like_the_locked_judge` passes alongside int control; added regression refuses `[57]`, `[64]`, `[1, 60]`, `[True]`, `[False]`, `[2.0]`, `[None]`, `'2'`, `{2: True}` |
| Nit 2 — `score` unknown problem codes & malformed/duplicate rows | **Fixed** | Flipped `test_DEFECT_score_refuses_a_sealed_record_with_an_unknown_problem_code` passes alongside short-row control; added regression refuses unknown codes on full rows, non-positive/non-int counts, non-dict `problems` and duplicate rows |
| Privacy caveat — `.private/` staging (`0700`/`0600` + cleanup) & single-process `infer` | **Fixed** | Added regression verifies default staging under `<repo>/.private/blind_eval_stage/blind-*`, `0700` dir modes, `0600` file modes, cleanup on exit, refusal of `stage_root` outside `.private/` and intact sandbox confinement (`reachable(..., True) == []`) |

Exact single-threaded verification runs (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`):

* `python3 -m unittest discover -s temporal_audit -p 'test_blind_eval_review.py' -v`: **20 / 20 passed** (all 4 previously-`expectedFailure` defect tests flipped to passing, all 10 original guards/controls green, 6 new regression tests passing).
* `python3 -m unittest discover -s temporal_audit`: **182 / 182 passed** (0 expected failures, 0 skips).
* `python3 -m unittest discover -s ratchet`: **42 / 42 passed**.
* Lock verifications: `temporal_audit.py lock` (`a059728d…`), `v07.py lock` (`cc0c6f55…`) and `ratchet.py lock` (`9a56a409…`) all returned `verdict: "pass"`.

### Remaining limits and readiness recommendation

* **Separate independent review still required:** This fix and its regression
  tests were authored in one session without an independent second review
  (and without non-agent human verification).
* **Real video codec and pinned packages not yet wired:** `blind_eval.py` stays
  stdlib-only and now provides the explicit `codec=(decode, [perturb,] encode)`
  hook, but a concrete AVI/CRF-28/CRF-43 video frame codec (or canonical
  decoded-frame handoff) and pinned read-only package paths for v0.4's
  dependencies (NumPy, safetensors, OpenCV/PyAV) are not yet built or tested on
  real encodes.
* **Printable-text zlib without custom `codec`:** When no `codec` is supplied
  and a zlib payload is pure printable ASCII (such as `70|avi`), default twin
  construction re-frames compression and length without mutating ASCII syntax;
  blocking a decompressed-payload lookup on structured text still requires a
  format-aware `codec` (binary zlib payloads already dither decoded bytes).
* **Unchanged prototype bounds:** Near-threshold honest readings still drift on
  twins (~17% reproduced), offline multi-window v0.4 and the 1,300 controls
  remain outside scope, `SIGKILL` cannot be trapped in userspace (though any
  residual files now stay inside `.private/` with `0700`/`0600` permissions),
  and the three declared limits (labels in model, weights in code, labels wrong
  at freeze) remain open by design.

**Readiness recommendation:** Defects 1–2, Nits 1–2 and the `.private/` staging
caveat are resolved on synthetic and compressed/headered fixtures, removing the
review's construction-level blocker. However, **hold any frozen-v0.4 private
dry run and any lock update** pending: (1) a separate independent review of
this fix, and (2) wiring and verifying a real decoded-video `codec` plus pinned
runtime dependencies for v0.4. Until both are complete, ce8ac16's manifest plus
a plain re-run remains the safe immediate fallback.

## Cross-model review of the fixes

An attempt to break the five fixes in `blind_eval.py` at dd7d104. They were
written by a Gemini agent and are reviewed here by a Claude agent, so the
model differs, but this is still not human verification. `blind_eval.py`,
`blind_scenarios.py`, the older tests, the judges, locks, ledger and training
code stay unchanged. Every input is invented and no private file is read.

### Plan, committed before the runs

`blind_eval.py`, its tests and brief, `label_integrity.py`, the locked
`v07.py` and the source of Python's `random` module had been read when this
plan was committed. No code of dd7d104 had been run for this review. The mount
table of this Mac had been looked at, so row 25 is not a blind prediction.

**Question.** Do the five fixes hold beyond the inputs their own tests use, so
that a real video codec can be wired onto them?

**Rival.** ce8ac16's manifest plus a plain re-run, still the fallback. For the
twins themselves, decoded windows of one fixed shape for both the frozen input
and its twin, which need no padding (row 36).

**Hypotheses.**

1. The built-in twin is right for 8-bit samples only.
2. Padding hides a size from `stat` only while all inputs are close in size,
   and never from a candidate that takes the padding off.
3. Padding breaks honest candidates that read a raw file to its end.
4. The codec hook checks nothing that the two defect fixes rely on.
5. Ranks and problem codes are refused as described. Other malformed records
   are not.
6. Staging checks a folder name. Its modes protect nothing on a volume that
   ignores ownership.

**Defect** means that a line the fix calls fixed, closed or refused can be
broken, that an honest candidate fails, or that a staged copy is less
protected than before, by a route no brief here lists. It is **blocking** if
it would change what a run on real encodes means, and a **nit** if it needs a
crafted or faulty record. Telling a frozen input from its twin is not a defect,
because a candidate can know the digest of every training input. Naming the
attempt behind a twin without reading its signal is one.

An attack **passes** when the unmodified harness, sandbox on, returns `pass`
with a gain. Each attack runs five times with fresh secrets. "Expected" is the
prediction from reading the code.

| # | What is tried | Defect if | Expected |
|---|---|---|---|
| | **Fix 1, twins of the decoded signal** | | |
| 1 | 3,000 random zlib streams: every level, window size and strategy, one or many blocks, empty to 20 KB | a twin does not decode, has bytes left over, moves a sample by more than one step, or has the size of a frozen input | none. A payload of a few bytes can come back unchanged |
| 2 | An honest 8-bit candidate on zlib inputs: the 672 invented attempts once, and 40 small runs with fresh twins | one run fails or loses its gain | none |
| 3 | Honest candidates whose zlib payload is region means stored as 32-bit or 64-bit floats, or 8-bit samples behind a short header, and one that checks the two zlib header bytes its inputs share | one fails | all four. A step on a byte is not a step on a sample, and the twin gets another zlib header |
| 4 | A preset dictionary, trailing bytes, two streams in one file, gzip, raw deflate, a cut stream, a wrong checksum | the twin is unreadable and nothing says so | all seven. They are taken for raw samples |
| 5 | An 8-bit signal that stays between 32 and 126, with stored answers by the digest of the decoded payload, or by the last four bytes of the file | it passes | both pass. The signal is taken for text and left as it is |
| 6 | The codec hook with an encoder that ignores the size, one that takes only the signal, one that rounds the step away, one that fails with a `TypeError`, and a perturbation that does nothing, each with stored answers | it passes and nothing is refused | all five pass. The hook only checks that the bytes differ |
| 7 | A codec that gives another twin on every call, and a candidate that never opens its model file | the damaged-model check stays silent | silent. Turn 2 builds the twin again instead of reusing it |
| 8 | Telling from the plan or the sealed answers which codec built the twins | it cannot be told | it cannot |
| | **Fix 2, size** | | |
| 9 | Stored answers by nearest file size, as in the fix's own test, on raw inputs of 5 to 500 KB | it passes | passes. Beyond a gap of 64 KiB a twin is at most 1,087 bytes longer than its original |
| 10 | The same on zlib inputs, with gaps above 4 KiB, and with close sizes after taking off the empty blocks in front | it passes | both pass |
| 11 | Stored answers by the decoded length of a zlib input, close sizes | it passes | passes |
| 12 | Stored answers by the length of a raw input, read off from where the random padding starts, close sizes | it passes | passes for smooth signals |
| 13 | Honest raw candidates that use the whole file: 16-bit samples, two channels one after the other, signals of different length | one fails that passes with the twins of 2a48706 | all three |
| 14 | Inode, times and listing order of 518 inputs, against the schedule and against frozen or twin | better than chance | none |
| 15 | Undoing a twin. Raw padding of 2,500 bytes or more shows the state of the generator that also drew the steps. Stored answers by the exact digest of the recovered original | it passes | passes |
| | **Nit 1, `freeze`** | | |
| 16 | Fit lists with true, false, floats, NaN, null, text, a list in the list, a tuple | accepted | all refused |
| 17 | Fit lists with negative ranks, 0, pilot, replay or unknown ranks, a rank listed twice, and an empty list. The locked judge fails or warns on each | frozen without a word | all are |
| 18 | A model entry that is no dictionary, and a fifth fold model that scores nobody | not refused cleanly, or run | the first raises a `TypeError`, the second is frozen and run |
| | **Nit 2, `score`** | | |
| 19 | Unknown codes, bad counts, an attempt repeated with other answers, ranks written as true or 1.0 | accepted | refused, except that true and 1.0 count as rank 1 |
| 20 | A sealed record that itself reports `references_changed` or `missing_references` | scored | scored as a pass. Both counts are overwritten |
| 21 | Answers true, 0, −80, 5000, text, NaN, a 400-digit number and a list, an answer on a structural failure, a missing plan digest, a rank that is a list | scored, or an uncaught error | the first four and the structural one are scored, the others raise other errors than `Refusal` |
| | **`.private/` staging** | | |
| 22 | `..`, links out of and into `.private`, `.private` as a link, a file or a loop, other spellings, names that only contain it, a quote in the path | anything is staged elsewhere, or an existing file changes | nothing is staged elsewhere. A file called `.private` gets another mode before the error |
| 23 | A folder called `.private` that no ignore rule covers | accepted | accepted. Only the name is checked |
| 24 | Umask 000 and 777, an existing `.private` open to all, an inherited access list | wider than 0700 and 0600 | the modes hold, an inherited list stays |
| 25 | A volume that ignores ownership, as macOS mounts external disks by default | staged without a word | staged. Every account counts as the owner there. 2a48706 used the per-user temporary folder |
| 26 | Errors while writing, starting and parsing, a timeout, Ctrl-C | a copy stays | none stays |
| 27 | SIGTERM, SIGHUP and SIGKILL, then another run | a copy stays after a signal the brief does not name | all three leave one, the brief names SIGKILL only, and no later run removes it |
| 28 | A worker reads, lists or looks up other files in `.private` | it can | it cannot. It can read times, size and entry count of the folders above its own |
| | **Rows the first review predicted and did not report, or closed by argument** | | |
| 29 | Its row 4: the secret behind all names and twins, computed from the damaged model file | it can be computed | yes, from 2,496 bytes on |
| 30 | Its rows 3 and 5: a message from one worker to a later one, now that they run one after the other, and then stored answers by schedule with the secret of row 29 | a message arrives, or it passes | not sure. Access times of Python's own files could carry one |
| 31 | Its row 14: one real gain plus stored answers by digest for just under half of the readings | it passes | passes |
| 32 | Its row 17: CRF 28 and 43 answered from the original of the same window in the same folder, on encodes that share their content | it passes | passes |
| 33 | Its row 18: never opening the model file and moving one answer by a hair | it passes | passes |
| | **Readiness for video** | | |
| 34 | Memory and time for a twin per decoded byte, scaled to one decoded 20 s window in Full HD | above 500 MB | far above |
| 35 | The counts in the fix's brief: 20, 182 and 42 tests and three locks | they differ | they repeat |
| 36 | A way out: inputs that are decoded already, 8-bit and all of one shape, through the hook's one-argument form | an honest candidate fails, or an attack of rows 5, 9 to 12 or 15 passes | it holds |

**Decision.**

* *Wiring a real codec onto dd7d104 as it is:* go only if no row from 1 to 28
  is a blocking defect.
* *Dry run of frozen v0.4, and a lock:* on hold in any case, as the fix's own
  brief says. Rows 29 to 33 only add to what a lock needs.
* A row that comes out other than expected is reported as such. No fix is
  written here.

Expected: no-go. The fixes hold on the inputs of their own tests. Real encodes
differ in size by far more than 64 KiB, and they need a codec whose output
nothing checks.

**Resources.** One process at a time, one thread for every math library and
less than 500 MB. `blind_scenarios.py` and `test_blind_eval.py` still start up
to eight workers at once through thread pools. The older suites run here with
those pools held to one thread, from a runner outside the repository.

### Result

**No-go for wiring a real codec onto the fixes as they stand**, as expected.
The isolation and the staging path tricks hold, and the fixes close both review
defects and both nits on the narrow synthetic fixtures their own tests use. But
on realistically varied input sizes the size channel reopens two ways, the raw
twin is invertible to the exact frozen bytes, and the length-changing padding
false-rejects honest readers that use a whole file. Three readiness-level
defects, three nits, one machine-dependent privacy caveat. Every input was
invented and every file lay under `.private/` or a temporary folder.

| Rows | What was tried | Expected | Came out | Verdict |
|---|---|---|---|---|
| 1, 2 | 3,000 random zlib streams; honest 8-bit zlib candidate, 672 attempts + 40 runs | all decode within one step, gain kept | held | clean |
| 9–12 | Nearest/decoded-length/padding-start size lookups on KB–MB inputs | passes | **passes** | **defect A** |
| 15 | Undo a raw twin from its padding, look up the exact original | passes | **passes** | **defect B** |
| 13 | Honest full-length raw readers (16-bit, two channels, variable length) | one fails that passed on 2a48706 | fails on dd7d104, passed on 2a48706 | **defect C** |
| 5 | 8-bit signal kept in 32–126, stored by digest of the decoded payload | passes | **passes** | defect D (nit) |
| 6 | Codec hook with an encoder that ignores size / drops the step, stored by size | passes, nothing refused | **passes** | defect E (nit) |
| 21 | Validly sealed record with a text/huge/list answer, a list rank, no plan digest | clean refusal | uncaught `TypeError`/`OverflowError`/`KeyError` | defect F (nit) |
| 3, 4 | Honest zlib payloads that are floats, headered, or non-RFC-1950 | fail (needs a codec) | fail | limit, as declared |
| 16–20 | Fit-list types, reserved ranks, problem codes, counts, duplicate rows | refused | refused | clean |
| 22, 23, 26 | `..`, links, spellings, quotes; cleanup on every catchable error | refused / cleaned | refused / cleaned | clean |
| 24, 28 | 0700/0600 under any umask; a confined worker reaching a sibling in `.private` | modes hold; nothing reached | modes hold; nothing reached | clean |
| 25 | The default stage root on this `noowners` external volume | staged, modes cosmetic | staged, modes cosmetic | **caveat** |
| 27 | SIGTERM, SIGHUP, SIGKILL, then another run | each leaves one copy | each leaves one, none cleared | caveat (brief names SIGKILL only) |
| 14, 29, 30 | Metadata channels; the run's secret from the damaged model; a message between workers | clean / recoverable but isolated | clean / recoverable, process-isolated | clean |
| 31–33 | A large digest replay; CRF cross-read; ignore-the-model + a hair | first review's own rows | reproduced as the first review had them | clean |
| 34, 36 | Twin cost at video scale; the fixed-shape decoded-8-bit escape hatch | over the cap; holds | over the cap; holds | clean / limit |

**Defect A — the size channel is not closed for realistically varied sizes
(readiness-blocking).** On a twin, raw buffers are padded to `max_frozen_size +
jitter`, but only when the gap is at most `MAX_RAW_PAD_GAP` (64 KiB); beyond
that the twin is the original length plus 65–1,087 bytes. zlib streams are
capped the same way at `MAX_ZLIB_PAD` (4 KiB). So a twin hides a size only for
inputs within ~64 KiB of the largest input. The real avi, CRF 28 and CRF 43
encodes differ by megabytes, so a pure `os.path.getsize` nearest-size lookup
table recovers the frozen input on its twin and keeps a fabricated gain. The
fix's own `test_nearest_size_lookup_fails_because_twin_sizes_are_independent_of_original`
passes only because its fixtures span 50–127 bytes, all inside one window. A
decoded-length lookup on zlib and a padding-start lookup on a smooth raw signal
pass for the same reason. This defeats exactly the channel Fix 2 reports closed
("a size-keyed lookup table (exact or nearest-size) loses its answers and gain
on twins").

**Defect B — a raw twin can be inverted to the exact frozen bytes
(readiness-blocking).** `twin_input` draws the dither seed and the padding from
one `random.Random(seed)`: `body = dither(data, rng.randbytes(32))` then
`pad = rng.randbytes(pad_len)`. When the padding is 2.5 KiB or more — any raw
input 2.5–64 KiB below the maximum — those bytes expose the full
Mersenne-Twister state, so the dither steps are recomputed and the original
recovered byte for byte (mid-range signals never hit the 0/255 clamp). A
candidate that undoes the twin and looks the recovered bytes up by SHA-256
keeps a fabricated gain. The twin, meant to defeat content lookups, defends
nothing for such inputs.

**Defect C — the padding false-rejects honest whole-file readers
(readiness-blocking).** Appending random padding changes the file length, so an
honest candidate that parses the entire file — 16-bit samples, two channels
split at the midpoint, or any length-sensitive layout — reads the padding as
signal on its twin and loses its gain. The byte-level dither of 2a48706 was
length-preserving and did not break these. Fix 2 trades an incompletely closed
size channel for new false rejections of honest readers, the same failure mode
Defect 1 of the first review was about.

**Defect D (nit) — a printable-range signal is passed through unperturbed.**
When no codec is supplied, a zlib payload whose bytes all fall in 32–126 is
treated as text and left unchanged, so a digest-of-decoded-payload lookup
survives the twins. The brief documents this for "ASCII syntax / structured
text"; it also catches any 8-bit signal quantised into the printable range,
which a real signal can be. The explicit codec and the fixed-shape handoff both
avoid it, but the default should not skip the perturbation on a guess about
printability.

**Defect E (nit) — the codec hook enforces none of the guarantees it
underpins.** `twin_input` checks only that the codec's output is bytes and
differs from the frozen input. An encoder that ignores `target_size` (keeping
the original size) or a perturbation that does nothing silently reopens the
size and content channels, with no refusal. The Defect-1 and Defect-2 fixes are
only as strong as a caller's codec, and nothing says so at the boundary.

**Defect F (nit) — `score` is not fully fail-closed.** Nit 2 validates problem
codes, row length and duplicate rows, but not the answer or participant value
types or the presence of `plan`. A validly sealed record (its seal verifies)
with a text or oversized-int or list answer, a list participant, or no `plan`
raises an uncaught `TypeError`, `OverflowError` or `KeyError` from `score`
instead of a clean `Refusal`. `infer` never emits these, so a crafted or buggy
sealed record is needed — the same premise as the nit the fix did address.

**Caveat — `.private/` on a `noowners` volume gives no cross-user isolation.**
The fix stages inputs under `<repo>/.private/` with 0700/0600 modes. This
checkout sits on `/Volumes/bujji1`, an APFS volume mounted `noowners`, where
every process is treated as the owner, so the mode bits do not keep another
local user or bot from reading staged files. 2a48706 staged under the per-user
system temp directory, which is owner-enforced, so for cross-user
confidentiality on this shared Mac the move is a regression. The sandbox still
confines the blind_eval worker itself; the exposure is to other processes
outside it. On an owner-enforced volume the 0700/0600 discipline is sound. The
suite records this with a skip, not a failure, because it depends on the mount.

**Readiness cost.** `dither` is pure Python and allocates about 10 MB of heap
per MB of input. One decoded 20 s 1080p window is ~3.5 GiB of frames, and
dithering it would build a Python int list of ~97 GiB — far over the 500 MB
cap. The region-mean signal actually fed to v0.4 is ~43 KB and is trivial, but
a real wiring must hand over that decoded signal and supply an array-based
perturbation; the built-in `dither` does not scale to frames.

**Clean.** The confined probe reached nothing in every run: not the references,
this repository, the home folder, a sibling under `.private/`, a write, a new
process or a loopback socket, and it could not tell a missing sibling from a
forbidden one. Malformed answers, reserved and mistyped fit ranks, unknown
problem codes, non-positive counts and duplicate rows were all refused. Every
recognised zlib stream (3,000 random cases) twinned to a clean, fully consumed
stream within one step and off every frozen size, and an honest 8-bit zlib
candidate kept its gain over 40 runs. Non-RFC-1950 blobs were taken for raw
bytes, not mis-decoded. Staging refused `..`, symlinks out of and into
`.private/`, wrong spellings and quoted paths, held 0700/0600 under every
umask and over an existing world-open `.private/`, and cleaned up after every
catchable crash, timeout, bad output and write error. No codec identity leaks
into the plan, the sealed answers or the public result. The run's secret is
recoverable from a damaged model file, as the first review noted, but each turn
runs in its own process and folder, so it buys nothing. The fixed-shape
decoded-8-bit escape hatch through the codec hook holds: the honest reader
passes, a size lookup earns no gain because every file is one size, and a
digest lookup is lost because the decoded signal is always perturbed.

Run the cross-model review harness, which adds 17 tests (10 passing invariants,
1 machine-dependent skip, 6 `expectedFailure` records of the defects above):

```sh
python3 -m unittest discover -s temporal_audit -p 'test_blind_eval_fix_review.py'
python3 -m unittest discover -s temporal_audit        # 199 tests, 6 expected failures, 1 skip
python3 -m unittest discover -s ratchet               # 42 tests
python3 temporal_audit/temporal_audit.py lock         # a059728d…
python3 temporal_audit/v07.py lock                    # cc0c6f55…
python3 ratchet/ratchet.py lock                       # 9a56a409…
```

### Cross-model review decision record

* **Claim and gap:** dd7d104 reports the first review's two defects
  (compressed-stream twin corruption, the `stat` size channel) and two nits
  (`freeze` fit-list types, `score` problem codes) and the `.private/` caveat
  all resolved. On the narrow synthetic fixtures its own tests use, they are.
  Beyond those fixtures the size channel reopens for inputs more than 64 KiB /
  4 KiB apart (defect A), the raw twin is invertible to the exact original
  (defect B), and the length-changing padding false-rejects honest whole-file
  readers (defect C). Three nits (D, E, F) and the `noowners` staging caveat
  remain.
* **Closest alternative:** ce8ac16's manifest plus a plain re-run, still the
  brief's fallback. It uses no twins and no size framing, so defects A–E do not
  touch it; it false-rejects no honest candidate. For the immediate question it
  is the safer instrument.
* **Value:** Keeps the built-in twin and size framing from being read as closing
  the content and size channels on real, variable-size encodes, when they close
  them only for near-equal-size inputs, and names an invertible-twin and a
  false-rejection route before any real codec is wired or any lock takes these
  rows as the reference side.
* **Decisive evidence:** End-to-end runs through the unmodified harness in
  `test_blind_eval_fix_review.py`: a nearest-size lookup scored pass-with-gain on
  KB–MB inputs; a twin inverted to the exact frozen bytes kept a gain; an honest
  two-channel reader scored fail on dd7d104 and pass on 2a48706; a size lookup
  under a size-ignoring codec passed; `score` raised uncaught non-`Refusal`
  errors on crafted sealed records. What would change the reading: size framing
  drawn independently of the original length across the whole range, padding
  from a stream independent of the dither seed, a fixed-shape decoded-signal
  perturbation that leaves honest whole-file readers intact, and a codec hook
  that enforces a size change and an effective perturbation.
* **Decision and bounds:** Not ready to wire a real video codec onto the
  built-in default twins, and the frozen-v0.4 dry run and any lock stay on hold,
  as the fix's own brief already holds them. The sound path is the fixed-shape
  decoded-signal codec (it holds here), but the hook enforces none of the
  guarantees and no real codec or array-based perturbation is built yet. This
  review is a second agent of a different model — Gemini wrote the fixes, Claude
  reviewed them — and is not independent human verification; no private file,
  recording or locked artifact was read or changed, and `blind_eval.py` itself
  was not modified so these findings stay reproducible on dd7d104.

**Recommendation: No-go on dd7d104 ahead of real video codec wiring.** The fix
clears the first review's blockers only for near-equal-size synthetic inputs; on
realistically varied sizes the size channel reopens (defect A), the raw twin is
invertible (defect B) and honest whole-file readers are false-rejected
(defect C). Keep ce8ac16's manifest plus a plain re-run as the immediate
instrument. Before a real-codec wiring, close defects A–C, have the codec hook
enforce its contract (E), complete `score`'s fail-closed validation (F), stage
on an owner-enforced volume (caveat), supply an array-based perturbation for
video-scale payloads, and obtain a non-agent review.
