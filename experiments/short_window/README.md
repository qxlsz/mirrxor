# Shorter webcam windows and bridging brief motion

**Mac app: Conditional-Go. Web app: No-Go until its own gate is fixed.**

Let the Mac app show an early number after 10 clean seconds. When a glance or a
white-balance step spoils a few seconds, leave those out instead of withholding for 20 s,
and bring the number back once the next 5 s confirm it. In simulated sessions like the
owner's, a current number was then available 58% of the time instead of 12%. None of the
937 added readings was more than 10 BPM off.

The conditions: POS path only, masking never without confirmation, never across a lost
face, a visible "early" label, and a silent check on real sessions before it is on by default.

**All signals are synthetic.** They clear building this. They are no evidence about accuracy
on people.

The plan was locked in `e046d3e`. Code and thresholds were frozen in `0ade01f`, and the
final seeds were run once after that. Every deviation is
[listed](#changes-after-the-lock).

## Result

Seconds out of 83, mean of 12 `owner_like` sessions. The first row is the owner's real
session.

| | Current number | Warm-up | Withheld | First number | Added readings: mean error, over 10 BPM | Previous person's number after a swap |
|---|---:|---:|---:|---:|---:|---:|
| Owner's real session | 10 | 41 | 32 | | | |
| S20, today's app | 9.7 | 40.0 | 33.3 | 20 s | | 2 of 12 |
| S10, only a shorter window | 38.4 | 20.0 | 24.6 | 10 s | 2.10, 2.5% | 2 of 12 |
| A10, only an early number | 36.8 | 20.5 | 25.7 | 10 s | 0.81, 0.0% | 2 of 12 |
| M20, only masking | 39.4 | 40.0 | 3.6 | 20 s | 0.59, 0.0% | **12 of 12** |
| A10M, both, as first planned | 58.8 | 20.6 | 3.6 | 10 s | 0.69, 0.0% | **12 of 12** |
| **A10C, both, with confirmation** | **47.7** | 20.6 | 14.7 | 10 s | 0.68, 0.0% | 2 of 12 |

After a lost face the number returns in 10 s instead of 20 s. After a white-balance step it
returns in 5 s. Today it mostly did not return before the session ended.

### What it shows

- **Shortening the window alone is the wrong fix.** With today's gate scaled to the window,
  false numbers on the four noise decoys fill 7.5% of the time at 10 s and 9.9% at 8 s,
  against 1.7% today. On pulses with a strong second harmonic, readings over 10 BPM off go
  from 5% to 14% and 17%. Changing only the constant `WINDOW` leaked about as much here and
  accepted fewer real pulses, 79% against 84% of windows. It also switches a guard off
  without a word. At 10 s or less `outside_band` can never fire.
- **Masking alone opens a hole that the plan had missed.** If someone takes the seat without
  a lost face, their skin colour looks like a white-balance step. Today that withholds the
  window. The mask bridges it and keeps showing the previous person's rate. Over all 72 swap
  sessions, development and final, this happened in 70. Today's app does it in 17.
- **Confirmation closes the hole**, back to 17 of 72. It costs 11 of the 49 extra seconds.
- **The early number has to pass a stricter gate, and that works.** On the four noise decoys
  it accepted 3 of 1,313 windows. On the same 288 full windows from three of them, today's
  gate accepted 51 and the strict gate none.
- **Regular movement and light still fool the app**, in the same sessions as today.
  One-sided periodic light passed as a pulse 45% of the time today and 47% with A10C. The web
  app's background check stopped all of it and would be worth porting to the Mac.
- **A10 is the simplest useful step.** It has no masking, needs no confirmation and brings 27
  of the 38 extra seconds. It passed every safety gate and missed only the coverage gate, with
  44.3% against 45%.

The released app already keeps the last number on screen with its age. Counting that, some
number is visible 35% of the time today and 73% with A10C.

### Gates

| Gate | A10C, Mac | A10M, Mac | A10S, web |
|---|---|---|---|
| G1 Coverage | pass, 57.5%, +45.9 points (42.7 to 48.5) | pass | pass, 56.9% |
| G2 First reading | pass, 10 s | pass | pass |
| G3 Added readings | pass, 0.68 BPM, 0 of 937 over 10 | pass | pass, 0.68 BPM, 0 of 1,657 |
| G4 All readings | pass, over 10: 0.8% against 1.7% | pass | pass |
| G5 Harmonics | pass, 0 added | pass | pass |
| G6 No-pulse noise | pass, 0.2% of judged windows, 0.10% of the time | pass | pass |
| G7 Periodic decoys | pass, none newly fooled | pass | **fail**, 2 sway sessions newly fooled |
| G8 Switch with a lost face | pass, 0 of 8 | pass | pass |
| G9 No regression on `still` | pass, 82.9% against 66.7% | pass | pass |
| G10 Resources | pass, 18.7 s, 56 MB, one thread | same run | same run |
| G11 Swap without a lost face | pass, 2 sessions and 12 s, same as today | **fail**, 12 sessions and 72 s | **fail**, 2 sessions against 0 |

A10X, which also bridges a lost face, showed the previous person in 8 of 8 switches. That
repeats the finding of `8ae9da4`. **Never bridge a lost face.**

## Wiring it into the Mac app

Only the POS path. The private ranker was fitted on 20 s windows and stays there. A
sensible order is A10 first, then masking and confirmation together. Never ship masking
without confirmation.

| Where | What |
|---|---|
| `features.py`, `resample`, `power`, `_features` | Take the window length T. Today 600, 300, 1800 and the 20 in the gap check are fixed. Pad the spectrum to 90·T points, so that every width counted in bins scales by itself |
| `features.py`, `detect_awb_step` | Return where the steps are, not only whether there is one. `resample` then hands the window on with them instead of dropping it |
| `features.py`, `pos` | Accept one keep flag per 1.6 s block and set the pulse of dropped blocks to zero before overlap-add. Nothing else in POS changes |
| New strict gate | Sections 5 and 6 of the plan, with signal share 0.35, plus the confirmation rule from the change log |
| `stream.py`, `push` and `_evaluate` | Section 4. Today's path first, then one strict attempt on the longest admissible window of 20, 16, 12 or 10 s. No retry with a shorter one |
| `session.py`, `comparison.py`, `session_quality.py`, `charts.py` | Carry the window length and a flag for early or bridged readings. Count them apart from Fresh, and never mix them into existing Watch errors. The trace drops signals that are not 200 samples long |
| Label | "Early", not "provisional". The app already calls Watch pairs provisional |
| Unchanged | Lost face, box jump, cut, frame gap, freeze and `RepeatGuard` still clear the history. Personalize stays paused |

[estimator.py](estimator.py) and [policies.py](policies.py) are the reference. Each rule has a test.

**Before it is on by default**, run it silently beside today's logic in consented sessions
with a chest strap or finger sensor, in bright and dim light. I suggest at least 10
sessions of 5 minutes. Switch it on if the added readings meet the project's target of at
most 5 BPM mean error and 10% over 10 BPM ([strategy](../../docs/training-strategy.md)),
and if a person who sits down never inherits a number more often than today.

## The web app

**Its own gate is the first problem.** Each 10 s half must hold 0.09 of the power in one 1 BPM
bin. A perfect tone reaches 0.110. Ordinary pulse variation spreads the peak to
0.058–0.085, so `camera.js` itself showed 2 numbers in 258 synthetic windows, and none on
`still` faces. The planned web arm A10Mw shows early numbers and then goes silent at 20 s.

A10S uses the strict gate at every length and keeps the background check. It reaches 57% on
`owner_like` with 0.68 BPM mean error, and passes every gate when measured against today's
Mac app. It fails G7 and G11 against today's web app, because an app that shows almost
nothing is almost never fooled.

1. Check on a real face whether the web app ever shows a number. If it does, the simulation is
   too hard on it, and this section needs another look.
2. If not, replace its acceptance rules with the strict gate. That means accepting the Mac
   app's present risk with regular head movement, which is the owner's decision.
3. Soften the reset after one bad frame. Until then masking has little left to bridge.

## How far it stretches

Added after the final run on new seeds, so it cannot change the verdict. Eight sessions per
cell ([stress.json](stress.json)).

| Harder sessions | Today | A10C | Added readings over 10 BPM |
|---|---:|---:|---:|
| As planned | 10% | 56% | 0 of 307 |
| Dim: pulse × 0.6, sensor noise × 2 | 8% | 18% | 0 of 71 |
| Restless: rate variation × 2 | 10% | 48% | 0 of 248 |
| Busy: five more disturbances | 2% | 18% | 0 of 107 |
| Swap with nearly the same skin | stale in 8 of 8 | stale in 8 of 8 | |

**The gain needs light and some stillness.** In dim light or constant fidgeting it falls to
11–16 points, by withholding and not by showing wrong numbers. A newcomer with nearly the
same skin fools today's app and every arm alike.

## Predictions

11 of 18 held: P1, P4, P7, P8, P10, P11, P12 and P15 to P18. These did not:

| # | Expected | Found |
|---|---|---|
| P2 | A10M 52–68%, M20 35–47% | 70.9% and 47.5%. A10 and S10 were in range |
| P3 | Each idea alone adds 20–35 points | A10 32.6, but M20 35.8 |
| P5 | An 8 s window accepts coloured noise 1.5 times as often as a 20 s window | 1.2 times, 35% against 29%. Fixed short windows leak mainly because they get to judge far more often |
| P6 | m(10) between 0.40 and 0.60 | 0.35, the lowest allowed value |
| P9 | Periodic decoys fool A10M about 10 s earlier | Same sessions, but a median of 0 s earlier. The strict gate mostly refuses them |
| P13 | Masking puts more windows within 5 BPM than cutting | All four ways got all 29 windows within 5 BPM. A glance rarely moves the peak. It trips the raw-colour check. Cutting and splicing was the least exact, 1.5 BPM against 0.5 |
| P14 | Welch no better than Hann by over 0.3 BPM at 8 s | 0.85 BPM better at 8 s and 0.30 at 10 s, without gates |

## Run it

Python 3.9 or later, standard library only. Use 3.12 or later to stay under 30 s. The app
ships 3.13. Results are identical on 3.9.6, 3.12.16 and 3.13.18, and 3.9 takes 46 s.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python3.13 -m unittest experiments.short_window.test_short_window
python3.13 -m experiments.short_window.test_short_window --reverse
python3.13 -m experiments.short_window.bench final       # Rewrites results.json with the same numbers.
python3.13 -m experiments.short_window.bench stress      # The same for stress.json.
python3.13 -m experiments.short_window.bench calibrate   # The same for thresholds.json.
```

All tables per scenario and arm are in [results.json](results.json).

[parity.json](parity.json) holds answers of the shipped code for the same frames. For the Mac
they come from the app's own environment with NumPy, for each session `s` and second `t`:

```python
from macpulse import features as f
keep = (times >= t-20) & (times < t)            # Frames of s, colours shaped (frames, 3, 3).
flags = set()
rgb = f.resample(times[keep]-(t-20), colors[keep], flags)
if rgb is not None:                             # None means withheld, for example awb_step.
    data = f.features(rgb)
    scores = data[1][f.BPM]
    answer = f._decide(f.measurements(data, scores), f.BASE_GATES)["bpm"]
```

For the web they come from `estimate` in `camera.js`, run in Node on the same frames.

## Limits

- Three colour averages per frame. No video, face detector, codec or camera driver. How often
  a real detector loses a face, and what a real glance does to the colours, is assumed.
- Sessions are the independent unit, not readings. No added reading was over 10 BPM off in any
  of 48 sessions, which still allows up to 7% of sessions to have one.
- Today's app is a port. It agrees with the shipped code on 98.4% of windows. Two shipped
  checks were left out, `color_jump` and `stale_chroma`. Neither would have fired in any final
  session, nor `color_jump` on any early or masked window that A10C showed.
- The `owner_like` timeline fits the owner's split. It is not their recording.
- Confirmation tests the rate, not the person. A newcomer with a similar rate passes, and the
  number is then about right.
- The masking rule was changed on development seeds after its first version failed. The final
  seeds were not touched by that, but the generator is the same.

## Changes after the lock

Made on development seeds, before any final seed was generated.

| Change | Reason |
|---|---|
| New hazard `swap`, 12 × 60 s, and gate **G11**: no more sessions and no more seconds with a stale number than the baseline | The plan only had a person switch with a lost face. If someone takes the place without one, today's app is protected by accident. The change of skin colour counts as a white-balance step and withholds the window. The mask bridges that step. On 60 development sessions S20 showed a stale number in 15 and the locked candidate **A10M in 58**. In half of the sessions the newcomer is a picture without a pulse |
| New arm **A10C**. It is A10M, but after a masked disturbance the number returns only once the stretch after it has lasted 5 s and shows the same pulse by itself: at least 0.35 signal share, a peak within 50 / seconds BPM (never tighter than 5), and two of three regions agreeing | It closes that hole, with 15 of 60, the same as S20. It shows a number only where A10M does, so it counts as a restricted form of A10M |
| New arm **A10S** for the web app. It is A10C with the strict gate at every length. Judged against S20w and, for information, against S20 | `camera.js` itself showed no number on any `still` window. Its 10 s halves reach 0.058–0.085 of the power and need 0.09. A10Mw therefore goes silent as soon as 20 clean seconds exist |
| The strict gate of the web arms also keeps the web app's background check | Without it they would drop a guard the web app has |
| The mask also drops blocks in which the brightness of a region moves 2.5 times more than in the median block. A clean stretch is a run of kept blocks | An expression that only changes brightness cancels in POS. It still tripped `spatial_correlation` for up to 19 s |
| Harder decoys. Sway shading 0.3–2%, with all regions moving together in half of the sessions. Flicker reaches the regions unequally | The shipped region check rejected almost all of them, for a reason that has nothing to do with window length |
| Fewer sessions: `owner_like` 12, other pulse scenarios 4 each, `n_coloured` 12, `n_sway` 10, other decoys and `switch` 8. Pulse rates rotate across scenarios | The time limit in section 12. The full suite took 20 s of processor time and 39 s on the busy machine. Now it takes 15 s |

**A10M already fails G11 here, so it can no longer end as Go.** The fallback order starts
with A10C. A10S cannot turn the web result into a Go.

Checks required by section 12, on the frozen code:

- **Instrument.** 933 windows of 20 s went through the shipped `macpulse/features.py`
  and through the port. 98.4% got the same decision, and 99.3% of the 449 rates shown by
  both agree within 1 BPM. Against `camera.js`, 99.6% of 258 windows got the same decision. It
  shows almost nothing on them, so rates were compared on 60 steady tones, where all agree.
  A small set of these answers is in [parity.json](parity.json) and is tested.
- **Generator.** S20 accepts every full window on `still` and 78% on `low_snr`.
- **Strict gate.** The rule gives m(T) = 0.35, its lowest value, at every length. The other
  three conditions already do the work. On decoys it accepts 0% at 20 s, 0.01% at 16 s,
  0.2% at 12 s, 0.4% at 10 s and 1.0% at 8 s, which is the limit
  ([thresholds.json](thresholds.json)).

Predictions for the new arms. They were made after seeing development seeds, so they are
weaker evidence than P1 to P15.

| # | Prediction | Confidence |
|---|---|---:|
| P16 | A10C on `owner_like`: Fresh 46–62%, 33–48 points above S20 | 90% |
| P17 | `swap`: A10M shows a stale number in at least 9 of 12 sessions, A10C in no more than S20 | 90% |
| P18 | A10S passes every gate against S20 and fails G7 against S20w, which is silent and so never fooled | 85% |

## Locked plan

### 1. The problem, and what the shipping code really does

In a real 92 s seated session on a MacBook camera, the Mac app showed Fresh 0:10,
Warm-up 0:41 and Withheld 0:32. The named causes were `awb step`, `outside band` and
`edge`. That recording is private and is not used here. Only this split is known.

The released code (Mac 0.4.1 at `1efceef`, web at `e1e43b3`) shows that those three
causes do not reset anything. There are two separate costs.

| Event | Where | Effect |
|---|---|---|
| Face missing at one check, box jump, cut, freeze, frame gap over 0.55 s | `macpulse/stream.py:141`, `:147`, `:152` | History is cleared. 20 s of Warm-up follow |
| White-balance step inside the window | `macpulse/features.py:157` | Every window that contains the step is withheld, for up to 20 s. History is kept |
| `outside_band`, `edge` | `macpulse/features.py:240`, `:244` | That window is rejected by its spectrum. History is kept |

The web app also waits 20 s (`webapp/public/camera.js:183`). It clears its history on
one bad frame (`:167`) or a jump of over 20 levels (`:177`), and has no
white-balance check.

A shorter window shrinks both costs. Masking only helps the second one, unless it
also bridges a lost face, which is a safety question of its own (section 2).

### 2. Decision record (`research-value-loop`)

- **Claim and gap.** A reading after 10 s, and masking of 1–3 s disturbances, can
  recover most of the lost time without more wrong numbers. No branch of this project
  has tested a window other than 20 s. The open objection is that short windows make
  chance peaks look strong.
- **Closest rivals.**
  1. *Change only the constant* (`WINDOW = 10`). Cheapest. Section 3 shows it silently
     disables a guard.
  2. *Drop the white-balance guard.* In the step study (`acd5fb3`,
     `awb_results_v2.json`) the path without the guard accepted 151 of 180 windows with
     one 3–8% step, all at the right rate, with a stand-in ranker. The guard that now
     ships accepts none of them. Dropping it would reopen false readings under periodic
     hunting, 13.3% in `e4b77f1`.
  3. *Show the last number with its age.* Already released in `986246e`. It hides the
     gap on screen but adds no measurement.
  4. *Bounded recovery of missed faces.* Tested and rejected in `8ae9da4`. Bridging
     gaps of up to 0.55 s kept the old person's rate on screen after a same-place
     switch, in up to 16 of 16 streams, where a hard reset failed in none.
- **Outside evidence, read directly.** Error grows steeply as windows shorten on most
  public sets, and less where motion or compression already dominates [1]. The true
  rate itself can differ by 4–10 BPM between window lengths at rest, so all arms need
  one shared reference [2]. POS on sliding 10 s windows gave a mean error of 1.25 to
  3.06 BPM on three public sets, but 6.05 to 36.55 BPM on four others [3]. A 10 s
  window can work, and it can also fail badly. I found no study that masks 1–3 s of
  motion inside a window and compares it with a restart. That is an unresolved search,
  not proof of novelty.
- **Value.** If it holds, the owner sees a number for most of a session instead of an
  eighth of it. If it fails, the 20 s window stays and the reason is known. Either way
  the apps get exact rules instead of a changed constant.
- **Decisive evidence.** One prospective run on fresh seeds, with the present app as the
  baseline, a 2×2 of the two ideas, no-pulse decoys and a person switch.
- **Decision and bounds.** One branch, one folder, one process, no production edits.
  Stop after the final run and the write-up. If the main arm fails a safety gate, use
  the fallback order in section 11. No tuning on final seeds.

### 3. What follows from arithmetic alone

For a Hann window of T seconds and a perfectly steady tone:

| T | Main lobe, half width | Separate cells in 42–180 BPM | Highest possible peak, share per BPM |
|---:|---:|---:|---:|
| 8 s | 15 BPM | 18 | 0.088 |
| 10 s | 12 BPM | 23 | 0.110 |
| 12 s | 10 BPM | 28 | 0.132 |
| 16 s | 7.5 BPM | 37 | 0.177 |
| 20 s | 6 BPM | 46 | 0.221 |

- **`outside_band` needs a peak of 0.12.** At 8 and 10 s no signal can reach that. The
  guard would never fire again, and nothing would say so.
- **Fewer cells make a chance peak hold more of the band.** The same threshold is
  therefore less safe in a short window.
- **The web app's half-window test is close to its limit already.** Each 10 s half must
  reach 0.09, and a perfect tone reaches 0.110. A half passes only if about 82% of its
  power sits in one steady peak.

### 4. Arms

Every arm sees the same frames and decides once a second. A lost face, box jump or
frame gap over 0.55 s clears the history in every arm except A10X.

| Arm | Window | White-balance step or tracked disturbance | Gate |
|---|---|---|---|
| **S20** | 20 s, as shipped | Step: withheld while inside | shipped |
| S16, S12, S10, S8 | fixed, shorter | as S20 | scaled |
| A10 | from 10 s, grows to 20 s | Step: history restarts 0.3 s after it | strict until 20 s, then shipped |
| M20 | 20 s | masked | strict if masked, else shipped |
| **A10M**, the candidate | from 10 s, grows to 20 s | masked | strict if short or masked, else shipped |
| A8M, A12M | as A10M from 8 or 12 s | masked | as A10M |
| A10X | as A10M | also bridges a lost face of up to 3 s | as A10M |
| S20w, A10Mw | web versions of S20 and A10M | web: no step check | web gate instead of shipped |

S20, A10, M20 and A10M form the 2×2. A10X exists to measure the known hazard and is
not a candidate.

**How the candidate decides.** It is additive. It never hides a number that the
present app would show, and every number the present app would not show must pass the
strict gate.

1. A clean full 20 s window goes through the shipped gate, as today.
2. Otherwise take the longest admissible window from 20, 16, 12, 10 s. If it passes the
   strict gate, show it.
3. Otherwise, if a 20 s window exists, do what the app does today.

There is no retry with a shorter window after a failed gate. That would give noise
several chances every second.

### 5. Estimator and gates

The benchmark ports the public Mac path (POS, no learned ranker) to the standard
library. Colours go to a 30 Hz grid by linear interpolation, then to 10 Hz by
averaging three samples. POS uses 1.6 s blocks with overlap-add. The spectrum is a
zero-padded Hann transform from 30 to 210 BPM, three points per natural cell of 60/T
BPM. That is 1 BPM at 20 s, as shipped.

- **Shipped gate.** `_decide` with `BASE_GATES`, plus the white-balance step guard.
  Not ported: `color_jump` and `stale_chroma`, which must never fire in this suite. A
  test checks that. The consensus median uses three regional POS signals instead of
  POS and CHROM.
- **Scaled gate.** The same constants, with all widths counted in natural cells instead
  of BPM. At 20 s it equals the shipped gate.
- **Naive gate.** The shipped constants in BPM applied to a short window. Reported in
  the window table only.
- **Web gate.** `estimate` from `camera.js`, at 20 s only, including its background check.
  The scenarios carry a background trace for it.
- **Strict gate.** The scaled gate and all of these:
  1. *Signal share.* The peak within ±60/T BPM holds at least m(T) of the 42–180 BPM
     power.
  2. *Harmonic ratio.* Power at half the rate is at most 0.5 of the power at the rate.
  3. *Sub-window consensus.* Two halves with equal clean support each peak within
     5·20/T BPM of the result.
  4. *Regions.* At least two of three regions peak within 5·20/T BPM of the result.
- **Rule for m(T).** On development seeds only, using the noise, photo and coloured
  decoys without events, take the smallest m from 0.35, 0.40 … 0.80 that lets the
  strict gate accept at most 1.0% of windows overall and 2.0% in each decoy. A
  shorter window never gets a lower m than a longer one. Pulse scenarios play no part
  in this choice.

### 6. Masking rule

POS already normalises every 1.6 s block by its own mean. A lasting level change
therefore harms only the blocks that straddle it. The mask drops blocks and keeps
the time axis, so the pulse phase stays correct across the gap.

- A block is dropped if a detected white-balance step lies inside it, or if its own POS
  amplitude exceeds 2.5 times the median block in the window.
- A detected step that is not masked still withholds the window, as shipped.
- A masked window is admissible if at least 10 s stay clean (8 or 12 s for A8M and
  A12M), at most 40% is lost, no hole is longer than 4 s, and the newest clean sample
  is at most 1.6 s old.
- Only samples up to the decision time are used.
- `spatial_correlation` and `temporal_noise` are computed per clean stretch, each with its
  own mean.

### 7. Scenarios

Three regions, RGB means at 30 fps. Skin and pulse colours follow the earlier studies
(`acd5fb3`, base 165/122/95, pulse 0.12/0.55/0.08 levels). Rates vary with breathing
(±1–4 BPM) and slow waves (±1–3 BPM). Unless noted, pulse strength is 0.55–1.0,
sensor noise 0.25–0.45 levels, and coloured colour noise 0.10–0.20% shared plus
0.08–0.18% per region. Faces blink every 3–6 s.

| Scenario | Sessions × length | Content |
|---|---:|---|
| `owner_like` | 16 × 83 s | Head turn with lost face at 22–27 s for 1–3 s, white-balance step of 3–12% at 48–54 s, tracked glance or expression of 1–3 s at 62–68 s |
| `still` | 6 × 60 s | No events except blinks |
| `awb_jumps` | 6 × 60 s | Three white-balance or exposure jumps, half of them returning after 1–3 s |
| `head_turns` | 6 × 60 s | Two head turns with a lost face for 1–3 s |
| `expressions` | 6 × 60 s | Three tracked glances or expressions of 1–3 s |
| `low_snr` | 6 × 60 s | Pulse strength 0.30–0.45, sensor noise 0.65 |
| `vfr` | 6 × 60 s | 18–30 fps drift, ±8 ms jitter, two drops of 0.15–0.45 s |
| `ramp` | 6 × 60 s | Rate changes by 15–30 BPM within 15–30 s |
| `breathing` | 6 × 60 s | Breathing sway at 0.20–0.33 Hz with a strong second harmonic |
| `harmonic` | 6 × 60 s | Second harmonic at 60–95% of the fundamental, 57–77 BPM |
| `sway_pulse` | 6 × 60 s | Pulse plus periodic head sway at 0.3–1.5 Hz, at least 15 BPM away |
| `n_noise` | 10 × 83 s | No pulse. Sensor noise, with the events of `owner_like` |
| `n_photo` | 10 × 83 s | No pulse. Static photo with codec-smoothed, partly shared noise and exposure drift, same events |
| `n_coloured` | 16 × 83 s | No pulse. Partly shared coloured colour noise, the hardest case for a spectrum, same events |
| `n_hunting` | 10 × 83 s | No pulse. Periodic white-balance hunting at 0.75–1.75 Hz, same events |
| `n_sway` | 10 × 60 s | No pulse. Head sway at ten fixed rates from 0.25 to 1.5 Hz |
| `n_flicker` | 10 × 60 s | No pulse. Periodic light at 0.8–2.5 Hz with 10–30% colour |
| `switch` | 10 × 60 s | Another person takes the same place during a 1–3 s lost face, at least 18 BPM apart |

The `owner_like` timeline is one that fits the reported split. It is not a
reconstruction of the owner's recording.

### 8. Scoring

- **Fresh, Warm-up, Withheld.** One state per second, as the app counts them. No face
  counts as Withheld. Coverage is the Fresh share of the session.
- **Reference.** The true mean rate over the last 8 s, the same for all arms. Eight
  seconds is the shortest window, so every arm has seen all of it.
- **Over-10.** Share of shown readings more than 10 BPM off.
- **Harmonic confusion.** More than 10 BPM off and within 5 BPM of twice or half the
  reference.
- **False reading.** Any number in a no-pulse session.
- **Added reading.** A second in which the arm shows a number and its baseline (S20 or
  S20w) does not. Scored alone, so that good 20 s readings cannot hide bad new ones.
- **Old-person reading.** After a switch, a number more than 10 BPM off whose window
  still includes the previous person.
- Sessions are the independent unit. Intervals are 95% session bootstraps with 2,000
  resamples, or exact binomial limits for counts of sessions.

Two small side tables use the same windows. One compares ways to handle a disturbance
in a 20 s window (leave it in, interpolate, cut and splice, mask in place). One
compares peak finding without gates at every T (zero-padded Hann, Welch with three
half-overlapping parts, median of three sub-window peaks).

### 9. Pass and fail

All gates apply to A10M against S20 on the final seeds, and again to A10Mw against S20w
where marked (w).

| Gate | Rule |
|---|---|
| G1 Coverage (w) | `owner_like` Fresh share at least 45%, at least 30 points above the baseline, lower interval limit at least 20 points |
| G2 First reading | Median at most 12 s on `owner_like` |
| G3 Added readings (w) | All pulse scenarios except `sway_pulse` and `switch`: mean error at most 3.0 BPM and over-10 at most 3.0% |
| G4 All readings (w) | Over-10 share at most 1.0 point above the baseline. No scenario from G3 with a mean error more than 1.5 BPM above the baseline |
| G5 Harmonics (w) | At most 1.0% of added readings, and at most 0.5 points above the baseline overall |
| G6 No-pulse noise (w) | `n_noise`, `n_photo`, `n_coloured`, `n_hunting`: the strict gate accepts at most 2.0% of the windows it judges, added false readings are at most 1.0% of the time, and at most 2.5% in any one of the four |
| G7 Periodic decoys (w) | `n_sway`, `n_flicker`: no session fooled that the baseline is not also fooled by. `sway_pulse`: over-10 share at most 5 points above the baseline |
| G8 Person switch (w) | No session with an old-person reading |
| G9 No regression | `still`: coverage not below S20, mean error at most 0.3 BPM higher |
| G10 Resources | One process and thread, under 30 s, under 200 MB, standard library only |

G3 to G8 are the safety gates.

### 10. Predictions

| # | Prediction | Confidence |
|---|---|---:|
| P1 | S20 lands near the owner's split on `owner_like`: Fresh 8–20%, Warm-up 44–54%, Withheld 30–46% | 80% |
| P2 | Fresh on `owner_like`: A10M 52–68%, M20 35–47%, A10 33–47%, S10 37–50%, with A10M the highest of these | 65% |
| P3 | Each idea alone adds 20–35 points over S20. Both together add at least 40 | 70% |
| P4 | Median first reading 10–11 s for A10M and 20–21 s for S20 | 90% |
| P5 | Shortening alone leaks. On `n_coloured` the scaled gate accepts at least 1.5 times as many windows at 8 s as at 20 s | 70% |
| P6 | The rule gives m(10) between 0.40 and 0.60, and m(20) at most 0.45 | 65% |
| P7 | Readings added by A10M: mean error at most 2.0 BPM, over-10 at most 2%, harmonics at most 0.5% | 70% |
| P8 | G6 passes for A10M | 70% |
| P9 | Periodic decoys inside the pulse band fool S20 and A10M in the same sessions. A10M shows the false number about 10 s earlier | 65% |
| P10 | `switch`: no old-person reading for S20, A10, M20 and A10M. A10X fails in at least 6 of 10 | 85% |
| P11 | `ramp`: S10 is at least 1.5 BPM better than S20. A10M stays within 1 BPM of S20, because it grows back to 20 s | 75% |
| P12 | `low_snr`: A10M gains less than 10 points, because the strict gate refuses most early readings | 65% |
| P13 | Side table: masking puts at least 10 points more windows within 5 BPM than cut and splice. Leaving the disturbance in is worst | 60% |
| P14 | Side table: at 8 and 10 s Welch is not better than zero-padded Hann by more than 0.3 BPM | 70% |
| P15 | On `still`, S20w shows at least 10 points less than S20, because of the half-window limit in section 3 | 70% |

### 11. Decision rule

- **Go.** A10M passes G1 to G10 and A10Mw passes every gate marked (w). Wire it into both
  apps behind a visible "provisional" label.
- **Conditional-Go.** The safety gates pass for a restricted form that still adds at least
  15 points on `owner_like`, or for one app only. Name the restriction. Fallback order:
  A10M, A12M, A10, M20.
- **No-Go.** No arm in that order passes all safety gates.

Whatever the outcome, synthetic data cannot justify switching it on by default. That
needs consented recordings with an independent reference. A10X cannot be recommended
by this study, whatever its numbers.

### 12. Seeds, development and limits

- **Development seeds 0–199** may be used freely for debugging, for m(T) and for the
  checks below. **Final seeds start at 5000**, are never looked at before the frozen
  commit, and run once. If a bug forces a second run, it uses seeds from 7000 and both
  runs are reported.
- **Instrument check.** On development windows at 20 s, the port must agree with the
  shipped `macpulse/features.py` on show or withhold in at least 90% of windows, and
  within 1 BPM in at least 95% of windows both accept. The same holds for the web
  estimator. This check runs outside this folder, because the shipped code needs NumPy
  and Node.
- **Generator sanity.** Amplitudes may change during development only to bring S20 to
  80–100% accepted full windows on `still` and 20–80% on `low_snr`. Results of other arms
  may not be used for this.
- **Time limit.** If the full suite takes over 25 s on development seeds, cut sessions
  evenly before the final run, never after.
- Order of commits: this plan, then code with tests and frozen thresholds, then results.
- `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `VECLIB_MAXIMUM_THREADS`
  are 1.

### 13. Sources

Read on 29 December 2026.

1. Gudi, Bittner, van Gemert (2020), [Real-time Webcam Heart-Rate and Variability Estimation](https://arxiv.org/abs/2012.15846), section 5.3.1 and figure 6. Beat-interval method, 2 to 64 s windows.
2. Mironenko, Kalinin, Kopeliovich, Petrushan (2020), [Remote Photoplethysmography: Rarely Considered Factors](https://arxiv.org/abs/2004.12695), section 5.
3. Nguyen, Nguyen, Li, Bordallo López, Álvarez Casado (2024), [Evaluation of Video-Based rPPG in Challenging Environments](https://arxiv.org/abs/2405.01230v1), section 3.4 and the POS baseline rows of table 7.
4. Wang, den Brinker, Stuijk, de Haan (2017), [Algorithmic Principles of Remote PPG](https://doi.org/10.1109/TBME.2016.2609282). POS, as cited by the project already. Not read again here.
