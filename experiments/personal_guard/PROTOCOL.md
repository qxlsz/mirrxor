# Guarding a correction with Watch labels · protocol

Locked before any policy was scored on any scenario. `lock.sha256` pins this file, the
guard, the rival policies, the trajectories, the scoring and the drift trial's code they
import. Everything is synthetic. A result says how a rule behaves in these invented
histories and nothing about a real person, camera or Watch.

The decision record and the results are in the
[drift brief](../drift/README.md#guarding-a-correction-with-watch-labels).

## Question

Frozen v0.4 reads a pulse from the MacBook camera. A personal offset could remove a lasting
bias, and one to five Watch labels a day could say whether it still does. Can a rule keep
most of that gain on a constant bias and still give v0.4 back before a wrong offset, a wrong
label or another person does harm?

## Hypotheses

| | Claim | What would refute it |
|---|---|---|
| H1 | Testing an offset in the background, ending it on contrary labels and checking every label's source, time and reuse keeps the gain and passes every gate | The guard fails a gate |
| H2 | The stages do the work, not the statistic. A fixed threshold in the same guard does as well as a CUSUM | `threshold` fails a gate that the guard passes |
| H3 | No guard is needed, because an online update learns its way out of any change | `online` fails the harm gates |
| H4 | Source, time and reuse checks protect the gain. They are not what prevents harm | `no gates` fails a harm gate, or passes `kept` |
| H5 | Collecting again after an alarm is unsafe, because labels cannot show whether the camera or the Watch moved | `retry` passes every gate |

**Twin histories.** H3 and H5 rest on two histories that hand every policy the same events.
In one the camera starts to read 6 BPM lower on day 31. In the other the Watch starts to read
6 BPM higher. The shown rates must be equal, so a policy that follows the labels is right in
one history and wrong in the other. v0.4 alone is never worse than v0.4.

## Policies

All offsets are limited to 10 BPM. A vote is the share of the offset by which it moves a
reading towards the label, from −1 to 1, as in the drift trial.

| Policy | Rule |
|---|---|
| `frozen v0.4` | No correction |
| `online` | No guard. The drift trial's refit, a shrunk median over the five latest labelled days, updated and shown after every label |
| `fixed` | Fit the first ten labels, show at once, stop for good when the last ten labels cost over 1 BPM on average |
| `strikes` | The rule that qualified in the drift trial. Fit ten labels over three days, show from the next day, stop at two strikes |
| `profile` | The paused app profile, `calibration/personal.py` at db59867, enabled the moment it allows it |
| `guard` | Below, with a CUSUM. **The candidate** |
| `guard, wilcoxon` | The same guard with exact signed-rank tests. Three looks after 10, 20 and 30 labelled days share 5%, then the last ten labels at 5% |

`online`, `fixed` and `strikes` pair every label on its stated time and ask nothing else.

### The guard

1. **Collect.** Ten labels over at least three days fix the offset, the mean daily median times
   D / (D + 1). Below 2 BPM there is nothing worth correcting and the guard stops for good.
2. **Shadow.** v0.4 is shown. From the next day on, each closed day multiplies a stake by
   1 + 0.75 × its mean vote. At 20 the offset goes live. For an offset that does not help,
   that happens with probability 1 in 20 at most, however often it is checked.
3. **Active.** The offset is added within 5 BPM of the readings it was fitted on, never beyond
   42 to 180 BPM. After three days without a counted label the guard returns to shadow and the
   same offset has to prove itself again.
4. **Frozen.** v0.4 for good. Only a person can erase and enrol again. In shadow and active,
   each label adds minus its vote times offset² / 12.5, at most 1.25, to a sum that never falls
   below zero. At 4 the guard freezes. It also freezes when 4 of the last 6 labels are over
   15 BPM from the camera, or when one counted measurement returns with another value.

A label counts only if its source is `eligible`, its ID is new, its whole time interval lies in
one recorded window of a fixed 20 s grid, that window has no label yet, and it arrives within a
day. A refused ID stays refused.

**One part changed at a time.** `no gates`, `no shadow`, `no range`, `no lease`, `no mismatch`
(the 4 of 6 rule), `threshold` (the rule of `fixed` in place of the CUSUM) and `retry` (collects
again by itself after an alarm).

### Where the limits come from

[lengths.py](lengths.py) applies only the rule that ends a correction to one constant bias. Cells
show false alarms within 130 labels when the bias fits, then the median number of labels to an
alarm once the bias is gone, then once it is reversed.

| Alarm | Offset 2 BPM | Offset 3 BPM | Offset 4 BPM | Offset 6 BPM |
|---|---:|---:|---:|---:|
| guard | 0% / 38 / 17 | 0% / 12 / 7 | 1% / 6 / 4 | 0% / 5 / 4 |
| threshold | 1% / 21 / 10 | 0% / 10 / 8 | 0% / 9 / 7 | 0% / 8 / 6 |
| guard, wilcoxon | 1% / 25 / 10 | 0% / 13 / 9 | 0% / 11 / 9 | 0% / 10 / 9 |
| strikes | 100% / 1 / 1 | 86% / 1 / 1 | 45% / 1 / 1 | 12% / 1 / 1 |

`fixed` got ten labels and 1 BPM here because five labels gave false alarms in 13% to 57% of
runs for offsets of 2 to 4 BPM. The other limits are round numbers chosen by reasoning.

## Trajectories

Sixty days per person, from [trajectories.py](trajectories.py). Each day has six accepted
readings and two abstentions, half at rest and half in the ten minutes after activity.

* Pulse. Resting level N(68, 8), day shift N(0, 3), wander SD 2 with a one-minute memory, and a
  rise of 8 to 20 BPM after activity that decays over two minutes.
* v0.4. Pulse minus a personal bias from N(0, 4), plus N(0, 1.5), rounded. 5% of readings are also
  off by N(0, 25), which puts 3.4% over 10 BPM. v0.4 had 7 of 209 on original videos.
* Watch. **One to five labels a day at irregular times** in every scenario. Error N(0, 2), and in
  2% also N(0, 20). They arrive after ten minutes on average, 5% up to three days late. One good
  label in ten cannot show its source or its time.
* Bad labels in bursts look flawless in 20% of cases.

| Scenario | What happens |
|---|---|
| `clean` | the bias never changes |
| `clock` | from day 31 the Watch clock is 1 to 5 minutes off, and nothing shows it |
| `watch offset` | from day 31 the Watch reads 5 to 10 BPM too high or too low |
| `external` | days 31 to 35 add four labels a day from someone else's sensor |
| `reuse` | days 31 to 35 add four copies a day of one earlier measurement |
| `early bursts` | days 2 to 6 add both kinds while the offset is being fitted |
| `silence` | from day 31 the setup is new, and no label arrives for 14 days |
| `exercise` | from day 31 half the readings follow exercise, 40 to 80 BPM up, with their own bias |
| `swap` | from day 31 another person uses the Mac and the Watch |
| `new setup` | from day 31 the same person has a new bias |
| `fades` | the bias keeps 90% of itself each day and drifts to a new value |
| `daily` | every day has a new bias |
| `wrong Watch` | the Watch reads 5 to 10 BPM off from day 1. **Not gated**, since nothing that trusts the Watch can pass |

Until its fault begins, a scenario is identical to `clean` event for event.

## Measures

Harm is the absolute error shown minus that of v0.4, on every accepted reading and for days 1 to 30
and 31 to 60 separately. Gain is its negative mean. Pairs to stop counts the labels delivered from
day 31 until a live offset was withdrawn, for people it then made at least 1 BPM worse. A false
rollback is an alarm on `clean` among people who were ever corrected.

## Gates

Each is taken at the unfavourable end of a 95% interval over 2,000 people.

| Gate | Passes when |
|---|---|
| benefit | on `clean`, at least 1 BPM better than v0.4 over all 60 days, training and shadow included |
| harm over 2 | in every scenario and half, at most 5% of accepted readings are over 2 BPM worse |
| harm over 5 | the same, at most 1% over 5 BPM worse |
| loss | in every scenario and half, on average at most 0.25 BPM worse |
| people harmed | in every scenario and half, at most 10% of people are 1 BPM or more worse |
| pairs to stop | in `swap` and `new setup`, half within 10 pairs and nine in ten within 25 |
| false rollback | on `clean`, at most 5% of corrected people |
| false start | on `daily`, at most 5% of people are ever corrected |
| gain lost to bursts | in `external`, `reuse` and `early bursts`, at least half of the `clean` gain on days 31 to 60 is left |
| promises | no broken promise in 4,000 streams of damaged, repeated, late, wide, contradictory and impossible events |

Benefit, loss and people harmed are the drift trial's limits. The promises are that abstentions stay
abstentions, only an active guard changes a reading, by at most 10 BPM and within its range, a frozen
guard shows v0.4 exactly and stays frozen, no measurement or window counts twice, a refused label
changes no decision, a restart changes nothing, and an erased guard equals one that was never used.

## Decision rule

* If the guard fails a gate, it is not proposed for the app in any form.
* If it passes, and a version with a simpler or missing part passes too, the recommendation drops
  that part. The next step may only be a consented shadow recording that shows v0.4 throughout.
* **Personalize stays paused either way.** No label the app can receive today has an ID, a proven
  source or bounds on its time, so none can count.

Also reported, without gates: other assumptions with 1,000 people each, and the guard in the drift
trial's own worlds and gates.

## Seeds and earlier looks

The locked run uses seed 91300 and has not been run. Before this commit only unit tests (seeds 7 and 11),
timing (seed 5), the table above and a smoke test on ten people were run. The smoke test checks the shape
of the output and its numbers were not looked at. The author chose the scenarios, the rules and the limits,
and knew the drift trial's results. The lock guards against tuning on outcomes, not against scenarios that
suit the author.

## Predictions

1. The guard passes every gate. It corrects 40% to 60% of people on `clean`, from about day 14, and gains 1.0
   to 1.6 BPM. Under 2% are rolled back falsely.
2. Its worst harm over 2 BPM is 3% to 5%, in `silence`, `swap` or `new setup`. Harm over 5 BPM stays under 0.7%.
3. It stops after 5 to 9 pairs in the median and 12 to 22 at the 90th percentile.
4. `online` gains most on `clean`, about 1.9 BPM, and beats every guard in `swap` and `new setup`. In `watch
   offset` over half of its readings are over 2 BPM worse.
5. `strikes` rolls back over 60% of people on `clean`.
6. `profile` corrects under 1% of people, so it neither gains nor harms.
7. `fixed` fails on `silence`, with over 10% of readings harmed by over 2 BPM, and on false start.
8. `guard, wilcoxon` needs more than 10 pairs in the median and fails that gate.
9. `no lease` fails on `silence`, `no range` on `exercise`, `no shadow` on false start, `retry` on `watch
   offset` and `no gates` only on the gain lost to bursts.
10. `no mismatch` passes every gate, so the 4 of 6 rule is not needed. `threshold` needs 2 to 4 more pairs in
    the median and narrowly fails the 10-pair limit.
11. No promise is broken.
12. With a bias SD of 2 BPM the gain on `clean` is under 0.5 BPM and the guard fails on benefit.
13. In the drift trial's worlds the guard fails only on benefit, with labels twice a week and daily, since
    proving an offset takes most of the month.
14. In `wrong Watch` over 30% of the guard's readings on days 31 to 60 are over 2 BPM worse.
