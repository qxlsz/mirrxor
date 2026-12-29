# Later-day calibration drift · protocol

Locked before the scored run. `lock.sha256` pins this file, the generator,
the arms, the scoring and the pilot baseline they import. Everything here is
synthetic. A result says how a method behaves in these invented worlds and
nothing about a real person or camera.

## Question

A person labels ten 30 s windows. Does the resulting correction of raw POS
still help on days 4 to 31, and what stops it doing harm when the bias moves?

"Class" means the block state, rest or active (A and B in the
[pilot](../../docs/calibration-pilot.md)). Class leakage means that the state
mix of the calibration labels, a state tag or a later label shapes a
prediction that should rest on POS and earlier labels alone.

## People and worlds

[worlds.py](worlds.py) draws each person once and reuses the draws in every
world. Days 1 to 3 hold two five-minute blocks, first rest, then active. Each
later day has two scored minutes, one per state, and one separate audit window
per state that is never scored.

* Pulse. Resting level N(68, 8), day shift N(0, 3), window noise N(0, 1.5),
  rise after activity 8 to 20 BPM with a two-minute decay.
* POS. Pulse minus the bias plus N(0, 1.5). In 8% of windows it is also off by
  N(0, 25), as when it locks onto another frequency. 5% of windows abstain
  and 3% of references are rejected, at random.
* Bias. N(0, 4) BPM on day 1. The worlds differ in what happens next.

| World | Bias after day 1 |
|---|---|
| `persistent` | stays |
| `fades` | keeps 90% of itself each day and drifts toward a fresh value |
| `daily` | new every day |
| `setup_change` | stays until day 11, then a new one stays |
| `state_bias` | stays, but the active state has its own |
| `no_bias` | none on any day |
| `compressed` | stays, and POS shows 70% of pulse deviations |
| `no_pulse` | POS is N(100, 25) noise |

Day 1 is bit-identical in the first four worlds, so any fit on day 1 is too.

## Corrections

An arm is a fit, a choice of labels and an option.

* Fits. `ridge` is the pilot's fit in `calibration/baseline.py`. `naive` adds
  the mean residual, `robust` the median. `by_windows` shrinks the mean as if
  windows of one day were independent. `shrunk` adds D / (D + 1) of the mean
  daily median over D labelled days. `x0.4` adds that fixed share.
  `median` ignores POS and repeats the median calibration pulse.
* Labels. `first` takes the earliest ten usable windows, as the pilot does,
  so they come from rest on day 1. `spread` deals ten over the same three
  recorded days and both states. A count after the name replaces ten.
* `+ rollback`. A later label votes between −1 and 1, the change in absolute
  error divided by the size of the correction. A correction starts with one
  strike, votes add to it, never below zero, and at two strikes raw POS
  returns the next day for good.
* `refit` recomputes the shrunk offset from the five latest labelled days.

Later labels come never, weekly (4), twice weekly (8), daily (28) or daily at
rest only. All but the last alternate states.

## Decisive test

Errors are averaged within a date, then over dates, on windows with both POS
and a reference. Gain is raw POS error minus arm error. An arm **qualifies**
for a test on real people only if it passes every gate, each taken at the
unfavourable end of a 95% interval over 2,000 people.

| Gate | Passes when |
|---|---|
| `benefit` | in `persistent`, at least 1 BPM better than raw POS and both personal medians |
| `loss` | in every world, neither state is more than 0.25 BPM worse than raw POS |
| `harmed` | in every world, at most 10% of people are 1 BPM or more worse |
| `change` | in every world, rest to active differences are at most 0.25 BPM worse |
| `no_pulse` | with no pulse in POS, no better than the better personal median |
| `leakage` | no prediction moves in the scramble test |

**Scramble test.** For days 4, 5, 12, 20 and 31, flip every later state tag,
shift every label from that day on by 40 BPM and mirror POS on all following
days. Predictions for that day must stay bit-identical. Four deliberate
cheats, using the same day's label, all future labels, POS of days to come or
the state tag, must each be caught.

## Also reported

* The gain the same day 1 fits show on the unused windows of day 1.
* Calibration with 2, 10 and 40 windows, and fixed shares from 0.2 to 1.
* How often the pilot's locked advance rule passes on days 4 to 10 over 500
  people with no window missing. A revised rule replaces the 1 BPM gain on
  change over raw POS with a lower bound above −1 BPM. The interval over
  dates is exact and replaces 10,000 draws.
* Persistence ratio. Products of daily median residuals at least three days
  apart, over their mean square, across ten dates.
* Gates over 1,000 people with one assumption changed at a time.

## Seeds and earlier looks

The locked run uses seed 80200 with 2,000 people and has not been run before
this commit. Development used seeds 1000 to 1003 and the tests 7, 8 and 11.
The limits were set before any arm was compared with them. The worlds, arms,
rollback rule and tables were settled on development seeds, so the lock
guards against a lucky seed and not against worlds that suit the author.

Expected from development:

1. `naive first` gains over 1 BPM in `persistent` and loses in `fades`,
   `daily` and `setup_change`, with the same fit.
2. Without later labels no named fit qualifies. A fixed share near 0.4 is
   borderline.
3. With labels twice a week and rollback, `shrunk first` and `shrunk spread`
   qualify, `naive first` and `ridge first` do not.
4. `ridge first` fails `change` on every label schedule.
5. An offset never passes the locked advance rule. `ridge first` passes in
   under 5% of pilots in `persistent`, `fades` and `daily`.
6. The scramble test moves all four cheats and no other arm.
