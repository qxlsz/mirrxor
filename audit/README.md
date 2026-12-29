# Pulse audit for v0.4 candidates

Independent regression checks on the published Pulse v0.3 results and a
reusable baseline-versus-candidate comparison. Standard library only
(tested with Python 3.9.6). Nothing here imports `pulse/`, loads weights,
reads recordings, uses the network or costs anything. Tests use the tracked
public aggregates and invented fixtures from `fixtures.py`.

**Research only.** A passing audit says the reported numbers are internally
consistent and no worse than the baseline on these gates. It says nothing
about physiological accuracy, other cameras or people, or release readiness.

## Run

From the repository root:

```sh
python3 -m unittest discover -s audit -v
python3 audit/pulse_audit.py aggregates pulse/expanded-results.json
```

The second command exits 1 because v0.3 fails the error gate against its own
prior model. That is the recorded result, pinned in `v03-report.json`.

## What is checked

| Check | Fails when | Needs |
|---|---|---|
| `over10` | more errors above 10 BPM than the baseline in any group and codec. Warns when the count holds but an error is new | aggregates |
| `coverage` | accepted original windows fall at all, a compressed codec loses over 25%, or people with output halve | aggregates |
| `all_window_yield` | within-5 counts per **all scheduled windows** fall, a denominator changes, or a cell or assigned participant is missing | aggregates |
| `noise` | any shared-noise control reaches 5 per 100, another negative control accepts more than the baseline, or a positive control degrades | aggregates |
| `disjoint_splits` | a participant is scored in two groups or outside its assigned group, groups overlap, or control seeds leave their range | windows |
| `paired_encodes` | a participant lacks windows 0–7 in any codec, labels differ across encodes or models, or the models scored different windows | windows |
| `aggregate_integrity` | counts, rates, MAE, matched and new-error figures cannot all be true together | aggregates |

Thresholds are command-line flags (`--help`). The defaults are this audit's
choice and are **not preregistered**. Fix them in the candidate's protocol
before scoring.

## v0.3 findings

Candidate versus prior in `pulse/expanded-results.json`:

* `over10` **fails** in five of six cells. Fresh 0 → 1, 0 → 3, 0 → 1 for
  original, CRF 28, CRF 43. Replay CRF 28 4 → 7 and CRF 43 1 → 2. Replay
  original holds at 2 but one error is new.
* `coverage` passes. Accepted windows and people with output rose or held in
  every cell.
* `all_window_yield` passes with one warning. Compressed yield rose 7 → 16 of
  128 fresh and 13 → 23 of 160 replay. Fresh CRF 43 added two readings and
  none within 5 BPM.
* `noise` passes. All 20 negative cells are 0/100 and all positives 100/100.
* `aggregate_integrity` passes. Every error sum is a whole number of BPM
  and lies inside the bounds implied by the counts. One warning: the fresh
  CRF 43 candidate MAE covers two windows from a single person. The
  publication filter withholds single windows, not single people.
* The EXPANDED.md table and prose claims, the replay overlap with
  `results.json` and `controls.json`, the split constants and all 16 tracked
  files in the two freeze manifests match.

## Comparing a new candidate

With aggregates in the same schema, against the v0.3 candidate as baseline:

```sh
python3 audit/pulse_audit.py aggregates pulse/expanded-results.json new-results.json \
  --baseline-key candidate --candidate-key candidate
```

Two files share no window-level pairing, so new errors on baseline
abstentions, split assignment and encode pairing are reported `not_run`.
For those, score both models on the same windows and write one private JSON
file per model:

```json
{"windows": [{"group": "fresh", "participant": 41, "window": 0, "codec": "avi", "label": 96, "bpm": null}],
 "controls": [{"group": "fresh", "kind": "shared", "seed": 10000, "bpm": null}]}
```

One `windows` row per scheduled window, codec and participant, including
abstentions (`bpm` null) and structurally invalid windows. `label` is the
contact reference in BPM. Codecs are `avi`, `28`, `43`. Control kinds are the
13 names in `expanded-results.json`. Then:

```sh
umask 077
python3 audit/pulse_audit.py windows .private/base.json .private/cand.json \
  --splits .private/splits.json --emit-aggregates .private/public.json
```

`--splits` maps group names to participant ranks and defaults to the v0.3
groups. The report adds per-cell `paired` counts with an exact sign test
over participants, since windows within a person are dependent. Per-window
files and the full report name participants and stay private. Only the
emitted aggregate file, with single-window MAE withheld, is meant to be shared.

## Gaps for candidate follow-up

* No exporter yet. `compare_expanded.compare` holds per-window errors in
  memory and prints aggregates only. The candidate branch needs a few lines
  to dump rows in the format above. Until then only the aggregate mode runs.
* Nothing here executes a model. Noise results are audited as reported
  counts. Rerunning the controls needs NumPy and the private checkpoints.
* Split and pairing checks trust the participant ranks and labels in the
  window files. Rank-to-recording mapping, packet counts and label
  alignment remain with `verify_pairs.py` on private data.
* Whether scored participants were seen in fitting is checked against the
  declared groups, not against the checkpoint.
* A new fresh group needs new ranks and new control seeds. Ranks 41–48 and
  seeds 9000–9099 and 10000–10099 were already used to judge v0.3, so
  reusing them is replay, not held-out evaluation. Pass a new `--splits`
  file. Seed ranges are fixed in `SEEDS` and need an edit.
* Gate thresholds are unregistered defaults. Counts are small (64 and 80
  windows from 8 and 10 people), so single-window changes flip gates. The
  sign test has little power at this size.
* Not covered: RMSE, signed bias, POS comparison, cross-codec intersections
  and per-flag rejection reasons from the original v0.3 report.
* Runs locally on demand. No CI is configured.
