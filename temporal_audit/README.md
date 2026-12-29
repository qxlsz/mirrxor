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

## Prospective participant coverage audit (isolated, experimental)

`coverage_audit.py` is a standalone, stdlib-only experimental diagnostic for
**future** matched baseline/candidate window rows. It imports nothing from
`pulse/`, activates no guard, edits no locked judge, lock manifest or ratchet
ledger, stays separate from stale report review and never opens replay or the
holdout.

**Review 37d0754 hardening.** An independent synthetic challenge in commit
`37d0754` (`qxlsz/sprint-coverage-review`) refuted the earlier `a922a0b`
public tables and guard proposal:

* The `a922a0b` `complementary_k5` public tables leaked 434 of 639 hidden
  cells on its own scenarios and 247 of 426 on eight new synthetic panels
  under a min/max algebraic audit (including via cross-encode comparisons,
  effective participants, quartile means, subgroup totals and trigger codes).
* The `a922a0b` `prospective_coverage_guard` failed three of five synthetic
  challenge criteria (harmless churn up to 7.7%, sparse baseline 3-of-4
  dropout passing, and wrong >10 BPM readings passing where silence was
  flagged) and is **not recommended or activated**.
* Operationally, `rows --out <dir>` named files from the suppressed summary
  (so a second candidate with the same public summary overwrote the first
  private report) and `--suppression none` still wrote a `coverage-public`
  file.

Following `37d0754`, `coverage_audit.py` (`schema: prospective-coverage-audit/2`)
was hardened as follows:

* **Status-only public output, never automatic approval.** Detailed public
  tables, counts, trigger codes, `apply_suppression` and `audit_disclosure`
  are removed. Public output carries at most one review status
  (`review_required` or `no_review_flag`, or `refused` on exit 2) alongside
  `automatic_approval: false`, `guard_active: false`, `prospective_only: true`,
  `holdout_eligible: false` and `replay_opened: false`.
* **No suppression-disabled publication.** `--suppression`, `--k` and `--out`
  are removed from the CLI, and `audit_matched_rows(..., suppression=...)`
  refuses any value other than `'status_only'`.
* **Explicit exclusive private destination.** `rows` requires
  `--private-report <file>` pointing to a non-existing file under `.private/`,
  rejects symlinks (including symlinked parents under `.private/`) and
  directories, creates missing `.private/` directories with mode `0700`,
  creates the report atomically with `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW`
  at mode `0600`, preserves any preexisting file untouched and writes no
  secondary public file or stray artifact.

```sh
python3 temporal_audit/coverage_audit.py synthetic
python3 -m unittest discover -s temporal_audit
```

For local private matched rows (`v07-pairs/1` windows or matched
`baseline`/`candidate` rows), `rows` refuses reserved holdout ranks 57–64
and writes detailed diagnostics only to the explicit `--private-report` file
while printing status-only JSON to stdout:

```sh
python3 temporal_audit/coverage_audit.py rows .private/dev/pairs.json \
  --private-report .private/dev/coverage/candidate-a.json
```

### Synthetic scenario check (private diagnostics vs status-only stdout)

All nine synthetic scenarios use invented rows matched to the tracked v0.4
grouped FIT development counts (28 participants × 8 windows × 3 encodes =
672 attempts; 158 accepted / 145 within 5 / 6 over 10; 154 structural
failures). When every participant has the same number of scheduled windows,
equal-window macro-averaged coverage equals pooled window coverage
identically (`158 / 672 = 0.235119`), so both miss total participant
dropout. Public stdout returns only the single status column below; all
counts and flag comparisons stay strictly in the private report.

| Scenario | Public `review_status` (stdout) | Key synthetic property verified in private diagnostics |
|---|---|---|
| `unchanged_pooled_8_of_28_lost` | `review_required` | 8/28 lose all readings at unchanged 158/145/6 pooled counts (`v07.py` `paired_regressions: pass`) |
| `promoted_pooled_8_of_28_lost` | `review_required` | 8/28 lose all readings at 160/153/0; passes unmodified locked `v07.py` (`may_propose_replay`) |
| `swap_churn_8_of_28` | `review_required` | 20→20 covered (8 lost all, 8 new); net people and effective participants unchanged |
| `per_encode_loss_crf28` | `review_required` | Overall coverage 28→28; CRF 28 loses 8/28 at unchanged 53/49/3 |
| `subgroup_collapse` | `review_required` | Overall 24→23 (3/24 lost); `stratum_a` loses 3/6 (50%) |
| `sparse_baseline_jitter` | `no_review_flag` | 4→5 covered, CRF 43 2→1 (`automatic_approval: false`) |
| `beneficial_over10_withholding` | `no_review_flag` | 2 people lose sole >10 BPM error (`automatic_approval: false`) |
| `benign_gains` | `no_review_flag` | 0 lost, +18 accepted, +24 within 5, 0 over 10 (`automatic_approval: false`) |
| `small_subgroup_disclosure` | `review_required` | Uneven sizes 4/8/8/8; zero counts or tables emitted publicly |

### Affected callers

* **Updated on `qxlsz/sprint-coverage-audit`:**
  * `temporal_audit/test_coverage_audit.py` — updated to assert status-only
    public output (`PUBLIC_KEYS` only, `automatic_approval: false`,
    `guard_active: false`), refusal of `suppression != 'status_only'` and
    removed CLI flags (`--suppression`, `--out`), exclusive `0600` creation
    under `.private/`, preservation of preexisting files/symlinks/directories,
    and zero stray artifacts or detailed stdout.
  * `temporal_audit/README.md` — updated CLI contract, review `37d0754`
    retraction of public tables and the `a922a0b` guard, and caller impact.
* **Affected out-of-branch caller (`qxlsz/sprint-coverage-review` at `37d0754`, untouched here):**
  * `temporal_audit/coverage_challenge.py` and
    `temporal_audit/test_coverage_challenge.py` import `coverage_audit`
    (`audit_matched_rows`, `admit_matched_rows`, `summarize_scope`,
    `evaluate_flags`, `build_synthetic_scenarios`, `V04_FIT_COUNTS`,
    `FIT_PARTICIPANTS`, `main`), read detailed `public['summary']` and
    `public['flags']`, invoke `main(['rows', ..., '--out', ..., '--suppression', 'none'])`,
    and pin the `a922a0b` SHA-256 of `coverage_audit.py`. Those challenge
    assertions describe the historical `a922a0b` version and are
    intentionally invalidated by removing detailed public tables, `--out`,
    and `--suppression`.
* **Unaffected (no references to `coverage_audit.py`, untouched):**
  `temporal_audit.py`, `development.py`, `v07.py`, `pulse_audit.py`,
  `lock.json`, `lock.sha256`, `v07-lock.json`, `v07.sha256`,
  `ratchet/ratchet.py`, `ratchet/ratchet-lock.json`, `ratchet/ratchet.sha256`
  and `ratchet/ledger.jsonl`.

### Research-value-loop decision record

* **Claim and gap:** Under the locked FIT development audit (`v07.py`) and
  ratchet (`ratchet.py`), pooled and per-encode window counts (and
  equal-window macro-averaged window coverage) can stay unchanged or improve
  while 8 of 28 participants lose every reading. In synthetic cross-checks
  against unmodified locked `v07.py`, `promoted_pooled_8_of_28_lost`
  receives `verdict: "pass"` and `decision: "may_propose_replay"`. However,
  review `37d0754` established that both the `a922a0b` public suppressed
  tables and the `a922a0b` heuristic guard fail their acceptance criteria.
* **Closest alternative:**
  * *Directly inspected repository priors:* `pulse_audit.py`
    (lines 56–65, 191–192, 209–215, 383–385), `temporal_audit.py`
    (lines 211–221, 407–416), `ratchet/ratchet.py` (line 61), and the
    review challenge `37d0754` (`coverage_challenge.py`), which recommends
    status-only public output and a baseline-calibrated private review rule
    (Rule C) rather than any active gate or published count table.
  * *Public literature context (secondary search summaries only; full PDFs
    not fetched here):* Selective classification can magnify group
    disparities under abstention (Jones et al., ICLR 2021), and tabular
    disclosure control requires min/max algebraic auditing beyond
    single-pass suppression (FCSM Statistical Policy Working Paper 22).
* **Value:** Removes the broken public-table disclosure surface and private
  report overwrite hazard from the experimental CLI without activating any
  unvalidated guard or altering locked judges or the ledger.
* **Decisive test:** `test_coverage_audit.py` verifies on synthetic rows
  that (1) public stdout and `public` return objects contain only
  `PUBLIC_KEYS` with `review_status` in `{'review_required', 'no_review_flag'}`
  and `automatic_approval: false`, `guard_active: false`; (2) passing
  `--suppression none`, `--out`, or `suppression != 'status_only'` is
  refused with zero files written; and (3) `--private-report` creates a
  single `0600` file exclusively under `.private/` while preserving any
  existing file, symlink, or directory untouched.
* **Limits:** Synthetic matched rows only; no private participant files,
  recordings, or stale reports were accessed. The underlying heuristic in
  `evaluate_flags` remains challenged per `37d0754` and is not activated as
  a gate; `no_review_flag` is never automatic approval.
* **Decision and bounds:** Keep `coverage_audit.py` isolated and experimental
  with status-only public output and no active guard. Do not edit locked
  judges, lock manifests, or the ratchet ledger. Next decision stays with
  the `37d0754` challenge roadmap (whether to approve the single private
  clustering count on existing v0.4/v0.3 FIT rows before deciding whether a
  separate private-review rule should later be independently checked).
