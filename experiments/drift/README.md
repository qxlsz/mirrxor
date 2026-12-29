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

A [follow-up](#guarding-a-correction-with-watch-labels) puts a guard around such a
correction and tests it against wrong Watch labels, exercise and another person.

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
   two later labels a week, alternating rest and active, with rollback. Ask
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

Follow-up to this trial. Synthetic people only, no cameras, recordings or participant data. The
[locked protocol](../personal_guard/PROTOCOL.md) holds every rule, scenario, limit and prediction.

**Not run yet.** This record and the protocol were committed before any policy was scored.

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
