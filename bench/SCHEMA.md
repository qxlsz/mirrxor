# MirrXor Bench input schema · `mirrxor-bench/1`

The bench reads one JSON Lines file. **Each line is one physical window under
one condition**, with the reference rate and every method's answer for it.
[`window.schema.json`](window.schema.json) is the machine-readable form.
`python3 -m bench validate FILE` applies everything on this page.

Supply rates and labels only. Unknown fields are refused, so names, file
paths, frames and waveforms cannot enter a report by accident.

## Record

```json
{"person_id": "S05", "day": 3, "start_s": 200.0, "window_id": "S05-d3-w10",
 "role": "test", "condition": "original", "reference_bpm": 79.0,
 "subgroups": {"light": "bright", "tone": "tone_a"},
 "estimates": [
   {"method": "pos", "bpm": 78.0, "latency_s": 0.0784},
   {"method": "model", "bpm": null, "reasons": ["insufficient_signal"], "latency_s": 3.1567},
   {"method": "model", "calibration_s": 300, "bpm": 81.0, "latency_s": 3.2377}]}
```

| Field | Type | Required | Meaning |
|---|---|---|---|
| `person_id` | token | yes | Pseudonymous study code. Never a name, email or account. |
| `day` | integer ≥ 0 | yes | Recording day index for that person. Larger means later. |
| `start_s` | number ≥ 0 | yes | Window start within the day. Orders calibration windows. |
| `duration_s` | number > 0 | no, default 20 | Window length. Sets calibration seconds and the real-time factor. |
| `window_id` | token | yes | Identifies the physical window. Its records across conditions share it. |
| `role` | `fit`, `calibration` or `test` | yes | See [Roles](#roles-and-splits). |
| `condition` | token | yes | Encode or capture condition, such as `original` or `crf28`. |
| `reference_bpm` | number 20–300 or null | yes | Independent contact reference. Null marks an unusable reference. |
| `subgroups` | object of token → token | no | Labels such as lighting or skin-tone band. |
| `estimates` | array | yes | One entry per method and calibration budget. May be empty outside `test`. |
| `schema` | `"mirrxor-bench/1"` | no | Optional version tag. |

Each entry in `estimates`:

| Field | Type | Required | Meaning |
|---|---|---|---|
| `method` | token without `@` | yes | Method name. The baseline defaults to `pos`. |
| `calibration_s` | number ≥ 0 | no, default 0 | Seconds of that person's labelled data the method used. |
| `bpm` | number 20–300 or null | yes | Null means the method abstained. |
| `reasons` | array of tokens | with a null `bpm` | Why it abstained. Must be empty when `bpm` is set. |
| `latency_s` | number ≥ 0 or null | no | Wall time for this method on this window. |
| `quality` | number or null | no | Accepted and ignored. |

A token matches `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$`. Numbers must be finite.
`NaN` and `Infinity` are refused. An arm is a method plus its budget, written
`model` or `model@300s` in reports.

## Rules across records

- A `window_id` and `condition` pair appears once.
- Records sharing a `window_id` agree on person, day, start, duration, role,
  reference and subgroups.
- At least one `test` record uses the baseline method without calibration,
  and at least one uses the baseline condition.
- **An estimate with `calibration_s` above 0 may appear only on a later
  day** than every `fit` and `calibration` window of that person.
- Its `calibration_s` cannot exceed the summed duration of that person's
  `calibration` windows with a valid reference.

Violations stop the run with exit status 2. Messages cite the record number
and never repeat field values.

## Roles and splits

| Role | Use |
|---|---|
| `fit` | The window helped fit or select a shared model. Never scored. |
| `calibration` | The window supplied personal labels. Never scored. Its reference feeds the personal constant control. |
| `test` | Scored if it lands in a split below. |

| Split | Test windows included | Arms scored |
|---|---|---|
| `held_out_people` | Every window of a person with no `fit` window | Uncalibrated arms |
| `future_days` | Windows on a later day than the person's last `fit` or `calibration` window | All arms |

A window can sit in both splits. Test windows of fitted people on or before
their last fit day are counted as `test_windows_excluded_in_sample` and
left out.

## How each dimension is computed

Errors are estimate minus reference in BPM. A window is scheduled for an arm
when its reference is valid, it has a record in that condition and, for a
calibrated arm, the person supplied enough calibration seconds. A scheduled
window with no entry for the arm counts as an abstention with reason
`not_reported`.

| Dimension | Report path | Definition |
|---|---|---|
| Shared windows | `splits.*.conditions.*.versus_baseline` | Both arms on windows both accepted. `delta_mae` is arm minus baseline, so negative favours the arm. Includes win, tie and loss counts and each arm's error on windows only it accepted. |
| Held-out people | `splits.held_out_people` | As above for people the shared model never saw. |
| Future days | `splits.future_days` | As above for later days. |
| Compression | `splits.*.compression` | Per arm, change in MAE from the baseline condition on windows it accepted in both. `versus_baseline.difference` holds both methods to windows both accepted in both conditions. |
| Calibration duration | `calibration` | Future days, baseline condition. All budgets of a method and the baseline share one set of common windows. Adds a personal constant, the median reference over the first labelled seconds in day and start order. |
| Coverage | `splits.*.conditions.*.arms.*` | Accepted over scheduled, abstention reasons, people with no accepted window, and accepted-set error rates (`within_5` / `within_5_rate` for `|error| <= 5` BPM; `over_10` / `over_10_rate` for `|error| > 10` BPM, null when `n = 0`). |
| Subgroup error | `splits.*.conditions.*.subgroups` (and baseline alias `splits.*.subgroups`) | Per label value for every condition (baseline and stress conditions). Reports `coverage`, `abstentions`, `people_without_estimates`, `mae`, `rmse`, `bias`, `person_macro_mae`, `within_5`, `within_5_rate`, `over_10`, `over_10_rate`, paired `versus_baseline`, and worst-vs-best `mae_gap`, `coverage_gap`, `within_5_rate_gap` and `over_10_rate_gap`. |
| Latency | `splits.*.conditions.*.arms.*.latency` | Mean, median, nearest-rank 95th percentile and mean latency over duration. Includes abstentions, which often return early. |

`delta_mae_ci95` is a percentile interval from resampling whole people with
replacement (2,000 draws, seed 42). It is descriptive, and null below five
people. Subgroup suppression runs independently per condition: groups with
fewer than five people (or fewer than five people with a valid reference when
any valid reference is present) are suppressed, adjustable with
`--min-group-people`. When exactly one group falls short, the next smallest
is suppressed too so the hidden cell cannot be recovered from condition totals.
`not_evaluated` names every dimension the input could not support.

Reports contain counts and aggregates. They never contain `person_id` or
`window_id` values.
