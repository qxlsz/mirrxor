# Does a personal correction still help on later days?

Sprint 01, trial 8. Synthetic people only, no recordings or participant data.
Research tooling, not for any health decision.

**Keep raw POS for now.** Ten labelled windows from day 1 cannot show whether
a person's POS bias will last. One identical fit cut later error by 1.44 BPM
where the bias stayed and added 1.44 BPM where it changed daily. Scored on the
rest of day 1, it looked 1.42 BPM better in both cases.

**A smaller, watched correction is worth testing on real people.** It spreads
the ten labels over three days, applies three quarters of the bias and goes
back to raw POS when later labels, two a week, turn against it. It passed
every gate below. The pilot's current fit passed on no label schedule.

The [protocol](PROTOCOL.md) and code were committed before the locked seed was
scored. All six expectations written there held. [Full results](results.json).

A [follow-up](#guarding-a-correction-with-watch-labels) put a guard around such a
correction and tested it against wrong Watch labels, exercise and another person.
The guard failed after exercise. The rollback used here misfires with daily labels.

## Decisive test

Fit once on day 1, then let the same person live through different months.
The bias stays, loses 10% of itself a day, changes daily, is replaced on day
11, or differs between rest and active. Day 1 is bit-identical in the first
four worlds, and so is any fit on it.

Cells show the gain over raw POS in BPM on days 4 to 31, positive is better,
then the share of people at least 1 BPM worse. The same-day split scores the
fit on the unused windows of day 1.

| Fit on ten labels | Same-day split | Persistent | Fades | Daily | Setup change | State bias, rest / active | Pulse change |
|---|---:|---:|---:|---:|---:|---:|---:|
| *raw POS error* |  | *4.68* | *4.60* | *4.60* | *4.64* | *4.63 / 4.61* | *4.30* |
| ridge first | +1.83 | +1.18 / 15% | −0.59 / 35% | −0.93 / 37% | −0.38 / 36% | +1.96 / −1.18 | −1.25 |
| naive first | +1.42 | +1.44 / 10% | −0.98 / 39% | −1.44 / 45% | −0.68 / 41% | +1.36 / −1.15 | 0.00 |
| by_windows first | +1.60 | +1.61 / 1% | −0.70 / 30% | −1.15 / 36% | −0.41 / 32% | +1.51 / −0.86 | 0.00 |
| shrunk first | +1.34 | +1.34 / 0% | −0.05 / 12% | −0.36 / 11% | +0.11 / 13% | +1.30 / −0.30 | 0.00 |
| shrunk spread |  | +1.83 / 0% | −0.22 / 21% | −0.30 / 9% | −0.06 / 26% | +0.74 / +0.63 | 0.00 |

`first` uses the ten earliest windows, all from day 1. `spread` deals ten over
days 1 to 3 and both states, rest and active. `ridge` is the pilot's fit,
`naive` adds the mean error, `by_windows` shrinks it as if ten windows were
ten independent days, and `shrunk` keeps D / (D + 1) of the bias seen on D
days. Pulse change is the error in rest to active differences.

## Which corrections qualify

A correction qualifies when it gains at least 1 BPM where the bias persists
and does no more than slight harm anywhere else. In every world it must stay
within 0.25 BPM of raw POS in each state and on pulse change, leave at most
10% of people 1 BPM worse, gain nothing from labels alone and pass the
scramble test. Columns give the supply of later labels, all with rollback.

| Correction | No later labels | Weekly | Twice weekly | Daily |
|---|---:|---:|---:|---:|
| ridge first | fails loss, harmed, change | fails loss, harmed, change | fails loss, harmed, change | fails change |
| naive first | fails loss, harmed | fails loss, harmed | fails loss, harmed | **qualifies** |
| shrunk first | fails loss, harmed | **qualifies** | **qualifies** | **qualifies** |
| shrunk spread | fails loss, harmed | fails harmed | **qualifies** | **qualifies** |
| refit | no labels to refit | fails loss, harmed | **qualifies** | **qualifies** |

* **Drift.** In the fading world the naive gain went −0.27, −0.98, −1.26 and
  −1.39 BPM over the four weeks. The shrunk spread fit with two labels a week
  went +0.66, +0.08, −0.02 and +0.01.
* **Naive bias.** The full correction needed a label every day. With two a
  week it still lost 0.44 BPM in the daily world and left 14% of people worse.
* **Shrinkage.** Count days, not windows. Ten windows from one day look like
  strong evidence, so `by_windows` barely shrinks. A full one-day correction
  lowers later squared error only when over half of that bias persists.
* **Rollback.** After the setup change on day 11 the watched spread fit lost
  0.63 BPM for a week, then gained 0.17 and 0.38. A rolled back person gets
  raw POS bit for bit. With no later labels, rollback can never act.
* **Shrinkage alone.** One fixed share passed without later labels, 0.4 of the
  three-day bias, with 9.8% of people harmed against the limit of 10%. Checked
  after the run on seed 1000, it failed there and under every changed
  assumption. With rollback, every share from 0.4 to 1 passed.
* **Weekly labels.** Only the half-size day 1 correction qualified. The
  larger spread one left 15% of people worse after a setup change.
* **Refitting** on the five latest labelled days, with rollback, did about as
  well. It gained 0.58 against 0.43 BPM after a setup change and lost 0.18
  against 0.11 BPM in the daily world.
* **Few calibration windows.** Two spread windows gave +1.04 / −0.80 BPM in
  the persistent and daily worlds, ten gave +1.83 / −0.30 and forty
  +1.88 / −0.27.

## Class leakage

"Class" is the block state, rest or active. The scramble test flips state
tags, alters labels from the predicted day on and changes later POS. Nothing
an honest arm predicts for that day may move.

| Arm, daily labels | Uses | Predictions moved | Persistent | Daily | No pulse, over median | Accuracy gates failed |
|---|---:|---:|---:|---:|---:|---:|
| shrunk spread + rollback | nothing it may not | 0 / 1200 | +1.70 | −0.04 | −17.83 | none |
| cheat same day | that day's own label | 1077 / 1200 | +0.38 | +0.31 | −22.34 | benefit, loss, harmed |
| cheat future | all later labels | 1015 / 1200 | +2.09 | +0.01 | −14.71 | none |
| cheat whole period | POS of days to come | 912 / 1200 | +1.04 | −0.46 | −14.12 | benefit, loss, harmed |
| cheat state tag | the state tag, no POS | 1143 / 1200 | −0.69 | −0.77 | +1.25 | benefit, loss, harmed, change, no_pulse |

* The cheat that reads future labels has the largest gain of any arm where the
  bias persists and passes every accuracy gate. Only the scramble test
  exposes it.
* The state tag alone beats a personal median by 1.25 BPM with no pulse in
  POS, so a gain does not prove that a pulse was measured.
* Labels taken only at rest hide a bias that differs when active. The naive
  fit gained 1.36 BPM at rest and lost 1.15 when active. Checking it daily,
  but only at rest, still lost 0.97 when active.

## Closest baseline

`ridge first` is [calibration/baseline.py](../../calibration/baseline.py)
unchanged, the five-minute arm of the [pilot](../../docs/calibration-pilot.md).
Its slope is the weak point. Fitted at rest it mostly learns POS errors. One
30 BPM error beside nine exact windows makes it remove 67% of every later
pulse change. It lost 1.25 BPM on pulse change even where the bias persisted.

The pilot's advance rule also asks for a 1 BPM gain on pulse change over raw
POS. An offset cancels in differences, so no offset can ever pass. Cells show
the share of 500 simulated pilots that pass the locked rule, then a revised
one that only asks for change to be at most 1 BPM worse than raw POS. In the
compressed world POS shows 70% of each pulse change.

| Pilot arm | POS outliers | Change gain | Persistent | Fades | Daily | State bias | Compressed |
|---|---:|---:|---:|---:|---:|---:|---:|
| ridge first | 8% | −1.22 | 0% / 27% | 0% / 12% | 0% / 1% | 5% / 14% | 0% / 14% |
| robust first | 8% | 0.00 | 0% / 45% | 0% / 17% | 0% / 0% | 0% / 15% | 0% / 28% |
| shrunk spread | 8% | 0.00 | 0% / 42% | 0% / 20% | 0% / 0% | 0% / 18% | 0% / 33% |

The locked rule is reachable when the labels cover both states and a slope has
something real to fix. Without POS outliers the slope fit then passed in 22%
to 29% of pilots in the last two worlds.

## Recommendation

1. Keep raw POS as the default and claim nothing for a five-minute correction.
2. Measure persistence next. This is the decisive test on real data. Take
   each person's median POS error per day, multiply days at least three apart
   and divide by their mean square. Above one half, a full one-day correction
   can pay off. In simulation 11 people over ten dates landed above it in 99%
   of groups when the bias persisted and in 0% when it changed daily. A single
   person managed 82%. [LADH](https://arxiv.org/abs/2506.09718) reports 11
   people over ten days. Access takes an institutional request. None was made.
3. If a pilot follows, its owner should settle four changes before locking it.
   Take the ten windows from all three recorded days and both blocks, which
   needs no extra recording. Use the shrunk offset without a slope. Collect
   two later labels a week, alternating rest and active, with rollback. Do not
   feed that rollback [more labels](#integration-decision). Ask
   for change to be no worse than raw POS instead of better.

## Limits

* The worlds are invented. Nothing here shows that POS has a lasting personal
  bias, or how large it is. With a typical bias of 2 BPM instead of 4, none
  of the four corrections rechecked qualified. The recommended one held under
  the other six changed assumptions.
* One author chose the worlds, arms and limits. The lock guards against a
  lucky seed only.
* Missing windows are random and references exact. Real failures cluster, and
  a watch reading has its own error and delay.
* The scramble test cannot see an arm that reacts to which labels are missing.
* Intervals cover simulated people. No neural or video method was run.

## Run it

Python 3.9 or later, standard library only, from the repository root.

```sh
python3 -m unittest discover -s experiments/drift
python3 experiments/drift/drift.py check     # repeats the locked run, about a minute
python3 experiments/drift/drift.py show      # every table, including those not shown here
python3 experiments/drift/drift.py try my_arm.py:my_arm
```

A repeat on Python 3.13 matched the committed Python 3.9 results. `try` puts
your own arm through the same gates and refuses the locked seed. An arm is a
function of `(history, later)` that returns one rate per later window and
`None` where POS is `None`. Any reference in `later` is a label you may use
from the next day on.

## Sources

Read for this trial, in full or in the parts cited.

* [Mukkamala et al. 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8516718/)
  on calibrated cuffless blood pressure. Accuracy soon after calibration is
  not enough. They ask for results beside a device that only repeats its
  calibration value, and for plots of change.
* [MetaPhys](https://arxiv.org/abs/2010.01773) is the closest published
  few-shot method. It adapts on 18 s per person and scores the remainder of
  the same person's recordings, so it does not test later days.
* [LADH](https://arxiv.org/abs/2506.09718) trains on seven of ten days and
  tests on one, the nearest later-day evidence found for camera pulse.
* [Saeb et al. 2017](https://doi.org/10.1093/gigascience/gix019) show that
  splitting records instead of people often overstates accuracy. The same-day
  split above is the same mistake across days.
* [Quer et al. 2020](https://doi.org/10.1371/journal.pone.0227709) found that
  daily resting pulse moves about 3 BPM within a typical week. The day shift
  here is wider because a single reading varies more than a daily average.

Only the bibliographic record was checked for
[Robinson 1991](https://doi.org/10.1214/ss/1177011926) on shrinking random
effects and [Page 1954](https://doi.org/10.1093/biomet/41.1-2.100) on
cumulative sum monitoring, the ideas behind `shrunk` and rollback.

## Guarding a correction with Watch labels

Follow-up to this trial. Synthetic people only, no cameras, recordings or participant data.

**The guard failed its locked test, so it does not go into the Mac app.** It shows a personal
offset on frozen v0.4 only after the offset has proven itself in the background, and gives v0.4
back when Watch labels turn against it. Harm stayed within the limits in eleven of twelve kinds of
history. After exercise it did not, and some bad offsets were withdrawn too slowly. The way back to
v0.4 itself always worked.

The [protocol](../personal_guard/PROTOCOL.md) and code were committed in 2294b51 before any policy
was scored. [Full results](../personal_guard/results.json).

### Integration decision

1. **Do not wire in the guard, not even in the background.** The locked rule excludes it in any
   form after one failed gate.
2. **Personalize stays paused, for the reason it was paused.** No label the app receives today
   carries an ID, proof of its source or bounds on its time. Given labels like that, the guard
   learned nothing and showed v0.4 throughout.
3. **Measure the bias before building more.** The guard gained 1.09 BPM when personal biases had an
   SD of 4 BPM, as assumed above. At 2 BPM it gained 0.21. Nobody has shown that v0.4 has a
   lasting personal bias on a MacBook camera at all. That needs labels with a known time first,
   so the [clock trial's bench session](https://github.com/qxlsz/mirrxor/blob/ed9122a/experiments/clock/README.md#next-decision)
   comes before any new guard.
4. **Do not use the two-strike rollback above with daily Watch labels.** On one to five a day it
   ended 73.6% of corrections within 60 days although the bias never changed.
5. **Do not switch the paused profile's own check back on and expect corrections.** It has to beat a
   plain offset by 1 BPM, so where the bias is an offset it corrected 0.1% of people.

### Where the guard failed

| Gate | Limit | Guard, least favourable end | Set by | Result |
|---|---:|---:|---:|---:|
| Gain on `clean` | at least 1.00 BPM | 1.03 BPM | clean | passes |
| Readings over 2 BPM worse | at most 5.0% | 5.5% | exercise | **fails** |
| Readings over 5 BPM worse | at most 1.0% | 1.1% | exercise | **fails** |
| Average loss | at most 0.25 BPM | 0.00 BPM | daily | passes |
| People 1 BPM or more worse | at most 10.0% | 0.0% |  | passes |
| Bad offsets gone within 10 pairs | at least 50.0% | 53.1% | new setup | passes |
| Bad offsets gone within 25 pairs | at least 90.0% | 89.4% | swap | **fails** |
| Good corrections rolled back | at most 5.0% | 2.1% | clean | passes |
| People corrected for a bias that changes daily | at most 5.0% | 0.5% | daily | passes |
| Later gain left after bursts of bad labels | at least 50.0% | 67.8% | early bursts | passes |
| Broken promises | 0 | 0 in 2,650,492 events | abuse | passes |

The promises are that a frozen guard shows v0.4 exactly and stays frozen, that nothing counts twice,
that a refused label or a restart changes nothing, and that an erased guard equals a new one. The
abuse is damaged, repeated, late, contradictory and impossible events, with 5,344 resets among them.

- **After exercise.** 92% of the harm came in the ten minutes after exercise, from readings whose
  pulse had fallen back into the range the offset was fitted on. The guard sees the number and not
  the state. Labels at rest kept confirming the offset, so two thirds of the corrections live on
  day 31 were still live on day 60. A second seed gave the same harm.
- **Slow stops.** 91.9% of bad offsets were gone within 25 labels, which is over 90% but not surely so.
- **No quick fix.** Looked at afterwards on another seed, so this is no test. Showing v0.4 for ten
  minutes after any reading outside the range cut that harm from 5.1% to 1.6%, and still missed the
  25-label limit. A more sensitive alarm met that limit and rolled back 5.7% of good corrections.
  None of four such changes passed every gate.

### Every policy

| Policy | Clean gain, BPM | People corrected | False rollback | Worst harm over 2 BPM | Worst harm over 5 BPM | Pairs to stop, swap | Pairs to stop, new setup | Gates failed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| frozen v0.4 | 0.00 | 0.0% | none shown | 0.0% | 0.0% | none shown | none shown | benefit |
| online | +1.73 | 100.0% | 0.0% | 57.3%, watch offset | 21.8%, watch offset | never / never | never / never | harm over 2, harm over 5, loss, people harmed, pairs to stop, false start |
| fixed | +1.52 | 98.2% | 14.8% | 15.0%, silence | 3.3%, silence | 8 / 25 | 8 / 25 | harm over 2, harm over 5, loss, people harmed, pairs to stop, false rollback, false start, gain lost to bursts |
| strikes | +1.16 | 98.2% | 73.6% | 9.4%, silence | 3.0%, silence | 4 / 9 | 4 / 9 | harm over 2, harm over 5, people harmed, false rollback, false start, gain lost to bursts |
| profile | 0.00 | 0.1% | 100.0% | 0.0%, early bursts | 0.0%, early bursts | none shown | none shown | benefit, false rollback |
| guard, wilcoxon | +1.01 | 47.4% | 1.6% | 6.2%, exercise | 1.3%, exercise | 11 / 27 | 13 / 26 | benefit, harm over 2, harm over 5, pairs to stop |
| guard | +1.09 | 48.6% | 1.2% | 5.1%, exercise | 0.9%, exercise | 9 / 22 | 10 / 22 | harm over 2, harm over 5, pairs to stop |

Clean gain covers all 60 days, training included. Harm is the share of accepted readings that were
worse than v0.4, in the scenario and the half of the 60 days where it was highest. Pairs to stop are
the median and 90th percentile of labels delivered until a bad offset was gone.

- `online` updates the offset after every label. `fixed` shows the first fit and stops once the last ten
  labels cost 1 BPM. `strikes` is the rollback that qualified above. `profile` is the paused app rule.
- The guard keeps 63.1% of the gain that updating without a guard has on a constant bias. The rest is
  the price of about two weeks in the background, and of leaving offsets under 2 BPM alone.

| Scenario | online | fixed | strikes | profile | guard, wilcoxon | guard |
|---|---:|---:|---:|---:|---:|---:|
| clean | 3.4% | 2.2% | 1.3% | 0.0% | 1.0% | 1.0% |
| clock | 11.0% | 2.2% | 1.3% | 0.0% | 0.9% | 0.9% |
| watch offset | 57.3% | 2.2% | 1.3% | 0.0% | 0.6% | 0.7% |
| external | 10.6% | 2.2% | 1.3% | 0.0% | 1.0% | 1.0% |
| reuse | 9.4% | 2.2% | 1.3% | 0.0% | 0.9% | 0.9% |
| early bursts | 9.8% | 5.5% | 4.5% | 0.0% | 0.8% | 0.8% |
| silence | 18.0% | 15.0% | 9.4% | 0.0% | 1.7% | 1.8% |
| exercise | 12.4% | 5.2% | 1.4% | 0.0% | 6.2% | 5.1% |
| swap | 5.2% | 3.2% | 1.3% | 0.0% | 3.0% | 2.5% |
| new setup | 5.2% | 3.2% | 1.3% | 0.0% | 4.0% | 3.3% |
| fades | 9.4% | 4.2% | 2.2% | 0.0% | 0.8% | 1.0% |
| daily | 14.8% | 3.2% | 1.1% | 0.0% | 0.0% | 0.0% |
| wrong Watch | 62.7% | 57.0% | 48.6% | 0.7% | 53.7% | 54.0% |

`wrong Watch` was never gated. A Watch that is off from the first day is learned as if the camera were,
and no rule that trusts labels can notice.

### The camera or the Watch?

Two histories hand every policy the same readings and labels. In one the camera started to read 6 BPM
off on day 31, in the other the Watch did. Cells show the gain in BPM after that day, then the share of
readings over 2 BPM worse.

| Policy | The camera moved | The Watch moved |
|---|---:|---:|
| frozen v0.4 | 0.00 / 0.0% | 0.00 / 0.0% |
| online | +4.06 / 3.8% | −1.20 / 46.5% |
| fixed | +0.96 / 2.0% | +0.92 / 1.0% |
| strikes | +0.69 / 0.9% | +0.67 / 0.4% |
| profile | 0.00 / 0.0% | 0.00 / 0.0% |
| guard, wilcoxon | +0.66 / 2.4% | +0.71 / 0.7% |
| guard | +0.70 / 1.8% | +0.68 / 0.8% |

The online update shows the same rates in both and is right in only one. So an alarm can end a
correction safely but cannot justify a new one. A guard that collected again by itself raised harm from
0.7% to 5.4% when the Watch had moved. Only a person who knows what changed should start over.

### What each part is worth

| Policy | Clean gain, BPM | People corrected | False rollback | Worst harm over 2 BPM | Worst harm over 5 BPM | Pairs to stop, swap | Pairs to stop, new setup | Gates failed |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| guard | +1.09 | 48.6% | 1.2% | 5.1%, exercise | 0.9%, exercise | 9 / 22 | 10 / 22 | harm over 2, harm over 5, pairs to stop |
| no gates | +1.12 | 48.6% | 1.0% | 5.3%, exercise | 0.9%, exercise | 8 / 21 | 9 / 22 | harm over 2, harm over 5, gain lost to bursts |
| no shadow | +1.39 | 54.1% | 6.5% | 5.7%, exercise | 0.9%, exercise | 9 / 22 | 10 / 23 | harm over 2, harm over 5, pairs to stop, false rollback, false start |
| no range | +1.13 | 48.5% | 1.3% | 6.3%, exercise | 1.1%, exercise | 7 / 18 | 7 / 18 | harm over 2, harm over 5 |
| no lease | +1.10 | 48.6% | 1.2% | 12.2%, silence | 2.2%, silence | 13 / never | 10 / 27 | harm over 2, harm over 5, people harmed, pairs to stop |
| no mismatch | +1.07 | 46.8% | 1.5% | 5.0%, exercise | 0.9%, exercise | 9 / 22 | 9 / 22 | harm over 2, harm over 5, pairs to stop |
| threshold | +1.09 | 48.4% | 2.5% | 4.8%, exercise | 0.9%, exercise | 10 / 21 | 10 / 20 | harm over 2, harm over 5, pairs to stop |
| retry | +1.10 | 49.0% | 1.2% | 5.4%, watch offset | 0.9%, exercise | 9 / 22 | 10 / 22 | harm over 2, harm over 5, pairs to stop |

Each row changes one part. `threshold` swaps the CUSUM alarm for the rule of `fixed`, and `retry` starts
over by itself after an alarm.

- **The kind of alarm hardly matters** (`threshold`). It did about as well as the CUSUM and failed the same
  kinds of limit.
- **Source, time and reuse checks protect the gain, not safety** (`no gates`). After bursts of bad labels
  the guard kept 73.0% to 95.5% of its later gain, and without the checks 17.0% to 39.6%. Harm from wrong
  labels stayed at or under 1.0% either way.
- **The three-day limit** (`no lease`) matters when labels stop. Without it harm in `silence` was 12.2%, not 1.8%.
- **The background stage** (`no shadow`) prevents false starts. Without it 27.1% of people were corrected for
  a bias that changed daily, against 0.2%.
- **The rule for labels 15 BPM away** (`no mismatch`) changed no gate, so a new design can drop it.

### Under other assumptions

| Changed assumption | Clean gain, BPM | People corrected | Worst harm over 2 BPM | False rollback | Gates failed |
|---|---:|---:|---:|---:|---:|
| none | +1.09 | 48.6% | 5.5% | 2.1% | harm over 2, harm over 5, pairs to stop |
| bias SD 2 BPM | +0.21 | 18.2% | 2.4% | 10.5% | benefit, pairs to stop, false rollback |
| bias SD 6 BPM | +1.84 | 62.0% | 6.5% | 3.5% | harm over 2, harm over 5 |
| Watch error SD 4.5 BPM | +0.64 | 30.6% | 2.7% | 21.6% | benefit, pairs to stop, false rollback |
| 15% of readings miss | +0.92 | 45.8% | 5.4% | 4.2% | benefit, harm over 2, harm over 5, pairs to stop |
| one label a day | +0.68 | 44.2% | 4.3% | 2.3% | benefit, gain lost to bursts |
| labels on two days in seven | +0.08 | 29.0% | 0.4% | 1.3% | benefit, pairs to stop, gain lost to bursts |
| half of good labels unproven | +0.77 | 45.0% | 3.6% | 2.6% | benefit, pairs to stop |
| no bad label looks flawless | +1.06 | 47.0% | 5.4% | 2.8% | benefit, harm over 2, harm over 5, pairs to stop |
| every bad label looks flawless | +1.06 | 47.0% | 5.4% | 2.8% | benefit, harm over 2, harm over 5, pairs to stop, gain lost to bursts |

Harm and false rollback are at the least favourable end of their intervals. Changed rows have 1,000 people
in place of 2,000, so their intervals are wider and limits fail sooner.

| Later labels in the drift trial | Persistent | Fades | Daily | Setup change | Gates failed |
|---|---:|---:|---:|---:|---:|
| twice weekly | +0.03 | 0.00 | 0.00 | 0.00 | benefit |
| daily | +0.85 | +0.05 | 0.00 | +0.09 | benefit |

In this trial's own worlds, above, the guard fails only on benefit. Proving an offset takes most of a
month there, where labels are exact and the simple rollback qualified.

### Predictions

Nine of the fourteen held. The central one, that the guard would pass every gate, did not. Four more were
wrong in part. The worst harm came after exercise and not when labels stop or people swap. Half the bad
offsets after a new setup took 10 pairs and not at most 9. The lead over the plain threshold was at most
one pair. The versions without the checks or the 15 BPM rule failed after exercise like the guard.

Of the protocol's hypotheses, H1 (the guard passes) and H3 (no guard is needed) were refuted. H2 (the stages
matter, not the statistic), H4 (the checks protect gain, not safety) and H5 (starting over is unsafe) were
supported. H4's own test could not tell, because the guard failed the same harm limits as the version
without checks.

### Decision record

- **Claim and gap.** Above, a shrunk offset with rollback qualified on two correct labels a week. A
  Watch could give one to five a day, and any of them may be wrong. The
  [Mac matching review](https://github.com/qxlsz/mirrxor/blob/db59867/docs/webcam-learning.md#mac-matching-review)
  paused Personalize because no label's window or reuse can be proven today. The
  [source audit](https://github.com/qxlsz/mirrxor/blob/69dcbce/watch_reference/README.md#watch-source-provenance-audit)
  found other sensors passing as the Watch, and the
  [clock trials](https://github.com/qxlsz/mirrxor/blob/ed9122a/experiments/clock/README.md) found that a
  clock step can look like a late delivery. Untested is whether any rule keeps the gain of a personal
  offset on frozen v0.4 when labels themselves can be wrong.
- **Closest alternatives.** In this repository, the two-strike rule above and the paused profile's own
  check before and after switching on. In print, [Podkopaev and Ramdas](https://arxiv.org/abs/2110.06177)
  test a deployed model for harmful shifts as labels arrive, against its own earlier risk (their
  equation 1), and leave the response open. [Feng, Emerson and Simon](https://arxiv.org/abs/1912.12413)
  approve model updates one after another, assuming a constant population. Comparing only with the last
  approved model let quality creep down, so this guard always compares with frozen v0.4.
  [Shin, Ramdas and Rinaldo](https://arxiv.org/abs/2203.03532) bound how often such alarms are false and
  mention a corrupted share of the data. Feng et al. set noisy labels aside (section 2.2). None asks
  whether two labels are one measurement or belong to this person. No novelty is claimed.
- **Value.** A pass gives Personalize a rule for the day its labels can be trusted. A failure means that
  day would not be enough. Neither shows that v0.4 has a lasting personal bias. On its 35 readings of
  independent original videos [v0.4 was off by 1.09 BPM](https://github.com/qxlsz/mirrxor/blob/db59867/pulse/v04-results.json)
  on average, so there an offset could only reach the usual 1 BPM target by making nearly every
  reading exact.
- **Decisive evidence.** Twelve gated scenarios and ten gates, set before the run. The sharpest test is
  a pair of histories with identical events, where either the camera or the Watch moved. A rule that
  follows labels must be wrong in one of them.
- **Decision and bounds.** Code only in `experiments/personal_guard/`. The Mac app, its profile and the
  ratchet are not touched. Personalize stays paused whatever the result.

### Limits

- **Invented histories.** One author chose the scenarios, rules and limits. The lock guards against tuning
  on outcomes only, and no one else has reviewed the code or the claims.
- **Six readings a day.** An app with one a second would meet stray readings outside the range all the time,
  so a pause after exercise needs a better trigger than one reading.
- **Labels better than today's.** The checks assume an ID, a source verdict and time bounds on every label, and
  that they catch 80% of bad ones. That share is a guess.
- **The Watch may be worse.** One study found an average error of 4.4 BPM at rest for an Apple Watch 4
  ([sparse Watch brief](https://github.com/qxlsz/mirrxor/blob/744cc96/experiments/sparse-watch/README.md)).
  With an error SD of 4.5 BPM in place of 2 the guard gained 0.64 BPM, and up to 21.6% of good corrections
  were rolled back.
- **Erasing is logical.** The guard then equals a new one, and refuses labels from before the new start by
  their time. It writes no file, and what Python leaves in memory was not examined.
- **Shares are not a health claim.** They describe these settings, not a person or a camera.

### Run the follow-up

Python 3.9 or later, standard library only, from the repository root.

```sh
python3 -m unittest discover -s experiments/personal_guard
python3 experiments/personal_guard/bench.py check     # repeats the locked run, about a minute on 18 cores
python3 experiments/personal_guard/bench.py show      # every table, including those not shown here
python3 experiments/personal_guard/explore.py         # what was looked at after the run
```

A repeat on Python 3.15 matched the committed Python 3.9 results. A separate script that shares only the
guard and the histories gave the same headline numbers. All tests and runs passed in a sandbox without
network, camera, microphone or private folders. One test compares the `profile` rule with the app's own
code from Git and is skipped where that commit is missing.
