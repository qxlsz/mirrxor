# Audit of lag alignment v2 (`5e871ea`): hold

**Do not integrate v2 into `mac_app/` or `webapp/` yet.** Its published numbers are real, every one came back exactly. But 11 of 20 locked attacks break v2's own limits, each with its whole 95% interval beyond the limit. All four parts of v2 fail at least one, so the locked rule gives **HOLD** for the package and for each part.

An accepted pair is **wrong** here when camera and Watch value differ by over 2 BPM, which is v2's own criterion.

1. **A pulse that dips and recovers counts as steady.** During guided breathing with a 16 to 19 s cycle, 72% of the pairs v2 accepts are wrong. With single dips of 8 to 14 BPM it is 16%, and half of the dips leave at least one wrong pair when a window comes every second.
2. **The lower floor lets rhythmic movement through.** v2 finds a pulse in 5.7% of windows that hold only movement noise spread over 14 BPM, and in 17.5% when it is spread over 9 BPM. The check the web app makes today accepts 0% and 0.5%.
3. **The fixed 7 s shift fails outside lags of 4 to 10 s.** On a 0.25 BPM/s ramp the mean error is 1.7 BPM at 0 s lag and 2.0 BPM at 15 s. v2's limit is 1.25.
4. **A calm person with a chest strap is refused.** v2 rejects 92% of windows at rest, because normal breathing moves the pulse by more than the burst guard allows.
5. **The functions trust their input.** Late, repeated or missing readings change accepted results without a warning.

The first problem has a cheap repair that held on fresh seeds. Problem 4 has one too. The others need more, see [what has to change](#what-has-to-change).

All signals are synthetic. The plan was pushed as [`2431fa7`](AUDIT_PLAN.md) before I ran anything, and the harness as `46233da` before it touched the locked seeds. The 11 reviewed files are unchanged.

## Verdict by part

| Part | Result | Decided by |
|---|---|---|
| Watch average, moved by 7 s | **FAIL** | Ramps fail at 0 and 15 s lag. A jump between the two passes. The averaging itself is sound: with a declared strap, none of 407 accepted pairs was wrong (post-hoc) |
| Half-window gate, 2.5 BPM | **FAIL** | 4 of 5 shape attacks |
| Half-window floor, 0.045 | **FAIL** | 2 of 8 noise attacks. It also adds wrong pairs in every shape attack that fails |
| Watch guard, 20 s | **FAIL** | Refuses the strap at rest, misses bursts behind a 15 s lag and dips with one lost reading. Long gaps pass |

## What has to change

1. **Look at the middle of the window too.** The two halves sit at 5 s and 15 s and give the middle no weight, so a dip centred there leaves them equal. In `one_dip`, 20 of the 21 wrong pairs came from windows centred within 2.5 s of a dip. A third 10 s spectrum over the middle, with all three within 2.5 BPM, cut the wrong share of accepted pairs from 22% to 0.9% for single dips and from 13% to 0.6% with a lost reading. It refuses guided breathing altogether. v2's calm sessions keep 98 to 100% of their windows. The cost falls on weak pulses, 69% accepted instead of 78%, and on six breaths a minute, 5% instead of 43%.
2. **Give movement its own check.** Even with the third spectrum, 1.7% of windows with 14 BPM noise pass and 6.3% with 9 BPM noise. A steady movement has the same spectrum as a pulse. Something outside the pulse signal has to tell them apart, such as face position.
3. **Shift only for a source whose lag is known.** With the lag known to 0.75 s, no ramp pair was wrong. This does not rescue the rest: 13% of accepted pairs stay wrong with single dips and 74% in guided breathing.
4. **Handle a slow Watch after a quick change.** The camera is steady again while the Watch still catches up. With a lag of 10 to 15 s, 29% of accepted pairs stay wrong around dips even with the third spectrum. No repair here solves this. An untested idea is to also require a steady camera pulse in the 20 s before the window.
5. **For a strap, run the guard on 5 s means.** Accepted windows at rest rose from 9.8% to 99.7%, none wrong.
6. **Clean the readings first.** Sort by time, drop values and times that are not finite, drop copies, require three different times, refuse gaps over 8 s between readings, and wait until the Watch window has ended.

Items 1 and 5 were tested on separate seeds. They are candidates for a v3 plan with new seeds, not for a merge.

## What holds

- White noise, v2's own 46 BPM noise, 1/f and 1/f² noise: 0 of 1,500 windows accepted for each.
- A weak pulse beside movement of about its own strength: 353 windows accepted, none wrong. The old floor accepted none.
- Six breaths a minute: 306 accepted, 3 wrong. The full-window check refuses the large swings.
- Two Watch gaps of 12 to 15 s: 667 accepted, none wrong.
- With a NaN or infinite reading, v2 refuses the windows it touches. No accepted answer changed.
- Against the live pairing the apps use today, v2 leaves fewer wrong pairs in 6 of the 10 lag and shape attacks, and more in 4.

Two sentences in the [README](README.md) no longer stand. Section 10 says the gate "guarantees `~0% >2 BPM` false errors across all unknown `4–10 s` Watch lags", but dips and guided breathing fail inside that range. Section 20 says the fixes work "without opening non-cardiac or low-SNR false-accept leakage", which holds for the noise v2 tried but not for narrower movement.

## Lag, shape and sample attacks

60 sessions each, 95% intervals in brackets. The limits are v2's own: 4% of all opportunities and 10% of accepted pairs, unless the last column says otherwise. The lag is 4 to 10 s unless a row gives another. The [plan](AUDIT_PLAN.md#attacks) has every setting.

| Attack | Accepted | Wrong, of all | Wrong, of accepted | Mean error, BPM | Result |
|---|---:|---:|---:|---:|---|
| `strap_rest`: calm person, declared chest strap | 7.9% (3.0 to 13.8) | 0% | 0 of 52 | 0.12 | **FAIL**, needs 75% accepted |
| `strap_as_watch`: strap labelled as a Watch, 0.25 BPM/s ramp | 26.1% | 7.3% (5.2 to 9.3) | 28.0% (20.4 to 35.8) | 1.72 (1.64 to 1.80) | **FAIL**, also over 1.25 BPM |
| `slow_watch_ramp`: 15 s lag, same ramp | 26.3% | 14.7% (11.9 to 17.6) | 56.1% (48.1 to 63.9) | 2.03 (1.98 to 2.08) | **FAIL**, also over 1.25 BPM |
| `slow_watch_burst`: 0 or 15 s lag, sharp bursts and a step | 30.7% | 6.7% (4.5 to 9.2) | 21.9% (15.4 to 28.8) | 1.03 | **FAIL** |
| `lag_jump`: lag jumps between 0 and 15 s, slow ramp | 64.2% | 3.3% (1.7 to 5.4) | 5.2% (2.5 to 8.6) | 1.28 | PASS |
| `one_dip`: dips of 8 to 14 BPM over 10 to 16 s | 20.2% | 3.2% (2.0 to 4.4) | 15.7% (11.0 to 20.3) | 1.06 | **FAIL** |
| `guided_breathing`: 16 to 19 s cycle | 14.2% | 10.2% (7.9 to 12.6) | 71.8% (59.0 to 84.1) | 2.76 | **FAIL** |
| `resonance_breathing`: 9 to 11 s cycle | 50.7% | 0.5% (0.0 to 1.3) | 1.0% (0.0 to 2.8) | 0.56 | PASS |
| `one_dip_slow_watch`: same dips, 10 to 15 s lag | 34.5% | 13.4% (10.6 to 16.2) | 38.8% (31.5 to 46.1) | 2.04 | **FAIL** |
| `one_dip_uneven_watch`: same dips, 3 s lag rising and 15 s falling | 37.3% | 8.7% (7.0 to 10.4) | 23.3% (19.7 to 27.0) | 1.58 | **FAIL** |
| `lost_reading`: same dips, one Watch reading lost in each | 25.1% | 3.6% (2.8 to 4.3) | 14.3% (11.7 to 17.0) | 1.11 | **FAIL** |
| `long_gaps`: two gaps of 12 to 15 s | 18.2% | 0% | 0 of 667 | 0.30 | PASS, limit 3% of all |

All 48 wrong pairs in `slow_watch_burst` came with the 15 s lag, none with 0 s.

**The Watch side is further off than the camera.** In the wrong pairs of `one_dip`, the camera is 0.9 BPM from the true weighted heart rate and the matched Watch value 1.9 BPM. A Watch that smooths does not only delay a dip, it flattens it, and no shift brings that back. The gates should refuse such windows. They cannot see them.

## Noise

1,500 independent windows without a pulse. **Cost** is the share accepted only because the floor for halves dropped from 0.09 to 0.045.

| Attack | v2 accepts | Cost of the new floor | Web rule today | Result |
|---|---:|---:|---:|---|
| `white`, `motion_46`, `pink`, `brown` | 0% each (0 to 0.26) | 0 | 0% | PASS |
| `motion_23`: spread over 23 BPM | 0.80% (0.46 to 1.39) | 0.80 | 0% | PASS |
| `motion_14`: over 14 BPM | 5.73% (4.67 to 7.03) | 5.73 (4.67 to 7.03) | 0% | **FAIL**, limit 1.5 |
| `motion_9`: over 9 BPM | 17.53% (15.69 to 19.54) | 17.40 (15.57 to 19.40) | 0.47% | **FAIL**, limit 1.5 |

The eighth attack, `weak_pulse_in_motion`, accepted 23.5% of windows with none wrong and passes.

## Which change is to blame, and what ships today

Wrong pairs as a share of all opportunities, with the share of accepted pairs in brackets. The last two columns are what ships, as v2 models it: the live comparison in both apps, and the web app's comparison after an import.

| Attack | v2 | Old floor | Old guard | Live today | Delayed today |
|---|---:|---:|---:|---:|---:|
| `strap_as_watch` | 7.3 (28) | 7.3 (28) | 1.0 (18) | 65.3 (65) | 0 (0) |
| `slow_watch_ramp` | 14.7 (56) | 14.7 (56) | 1.5 (56) | 9.2 (9) | 100 (100) |
| `slow_watch_burst` | 6.7 (22) | 5.6 (21) | 6.6 (31) | 9.0 (20) | 15.1 (33) |
| `one_dip` | 3.2 (16) | 2.3 (12) | 3.2 (19) | 8.0 (15) | 15.7 (38) |
| `guided_breathing` | 10.2 (72) | 2.5 (47) | 9.2 (70) | 7.3 (49) | 8.0 (55) |
| `one_dip_slow_watch` | 13.4 (39) | 10.0 (34) | 14.0 (39) | 6.9 (14) | 23.5 (60) |
| `one_dip_uneven_watch` | 8.7 (23) | 4.3 (14) | 8.7 (23) | 4.6 (9) | 6.9 (18) |
| `lost_reading` | 3.6 (14) | 2.3 (10) | 3.8 (15) | not run | not run |

The old floor worked as an accidental check. A pulse that changes speed inside a half spreads its peak and failed 0.09. At 0.045 it passes. The lower floor is still worth having, since it brings noisy calm sessions back, but it needs the third spectrum beside it.

## Repairs, on fresh seeds

Accepted windows, then wrong pairs as a share of accepted. R1 keeps today's check that each half lies within 5 BPM of the full window. R2 adds the third spectrum. R3 is R2 plus a refusal of gaps over 8 s between readings. It changed only `lost_reading`, from 0.6% to 0.1%.

| Session | v2 | R1 | R2 |
|---|---:|---:|---:|
| `one_dip` | 20.6%, 22.2 | 18.3%, 12.5 | 16.2%, **0.9** |
| `guided_breathing` | 12.1%, 71.2 | 8.1%, 57.1 | 0%, none accepted |
| `one_dip_uneven_watch` | 32.7%, 14.7 | 29.1%, 4.1 | 27.4%, **0** |
| `lost_reading` | 23.8%, 13.0 | 22.1%, 6.5 | 20.7%, **0.6** |
| `one_dip_slow_watch` | 31.9%, 40.0 | 29.0%, 34.0 | 26.1%, 29.1 |
| `slow_watch_burst` | 34.1%, 20.0 | 34.1%, 20.0 | 31.0%, 16.6 |
| `resonance_breathing` | 42.9%, 0.8 | 39.1%, 0 | 5.2%, 0 |
| v2's `steady_calm` | 100%, 0 | 100%, 0 | 100%, 0 |
| v2's `steady_hrv_noisy` | 100%, 0 | 100%, 0 | 97.7%, 0 |
| v2's `ramp_0p25` | 25.2%, 0 | 25.2%, 0 | 25.2%, 0 |
| v2's `stress_low_snr_cardiac` | 77.5%, 0 | 77.5%, 0 | 69.1%, 0 |
| `motion_14`, false accepts | 4.8% | 4.7% | 1.7% |
| `motion_9`, false accepts | 17.5% | 16.9% | 6.3% |

The six pair attacks that failed on the locked seeds failed again here, and the noise rates came back.

## Input checks

20 sessions, 1,120 windows each. A **silent change** is an accepted pair that the clean list rejects, or whose reference moved by over 0.5 BPM. P7 is the calibrated policy that README section 20 recommends for recovery.

| Damage | v2: accepted, of which silent changes | P7 |
|---|---:|---:|
| Two readings swapped | 232, 18 | 481, 33 |
| A block delivered late | 114, 36 | 274, 29 |
| Copies, with a reading every 8 to 10 s | 212, 168 | 408, 274 |
| Asked when the camera window ends | 172, 85 | 341, 59 |
| One NaN BPM | 172, **0** | 548, 171 with a NaN reference |
| One infinite BPM | 172, **0** | 548, 171 with an infinite reference |
| One NaN time | 89, **0** | 548, 214 |

- The Watch window ends 7 s after the camera window. Asked at once, v2 answers anyway, and half of those answers are later withdrawn or moved.
- Two readings and a copy count as three.
- A hole of up to 10.5 s in the middle still passes the 75% coverage rule. With a reading every 5 s, that is one lost reading.
- With a reading every 8 to 10 s, v2 accepts 21.5% of calm windows. It needs the 5 s spacing of a workout.

## In the apps

- **Web.** The findings carry over to the shipped `peak()` in `camera.js`. False accepts are 4.4% at 14 BPM and 15.6% at 9 BPM, against 0% and 0.4% today. In guided breathing 43 of 64 accepted pairs are wrong, today 46 of 78. With single dips v2 is better, 15 of 92 against 86 of 211.
- **A trap in JavaScript.** `peak()` returns `null` for an unclear half, and `Math.abs(null - null)` is 0. A direct port of the 2.5 BPM gate accepts two failed halves. At 14 BPM that alone lifts false accepts from 4.4% to 6.0%.
- **Mac.** [`features.py`](../../../macpulse/features.py) has no 0.09 floor and no rate per half. It checks that both halves hold power at the chosen rate. v2's two camera gates have nothing to replace there, and neither v2's evidence nor this audit covers that estimator.
- **Both.** [`Session.pair()`](../../../mac_app/session.py) takes a reading from the last 1.6 s of a window. v2 needs readings up to 7 s after it, so pairing becomes a later, separate step.

## After the locked run

These checks explain the results and do not count toward the verdict.

- **The failures also happen inside the published lag range.** The one Watch measurement in our briefs, eight sleepers with a Series 2, found [0 to 12 s](https://github.com/qxlsz/mirrxor/blob/1f12d83/docs/watch-stream-clock-drift.md). At 12 s, 40% of accepted pairs are wrong with single dips, 91% in guided breathing and 32% with bursts. Ramps stay just inside, with a mean error of 1.24 BPM.
- **With a slow Watch there are two causes.** In `one_dip_slow_watch`, 43 wrong pairs came from windows centred on a dip and 44 from elsewhere, mostly after it. My plan counted this attack against the half-window gate alone. The second half belongs to the lag.
- **A declared strap is the safe reference.** With v2 as it is, 0 of 407 accepted pairs were wrong on ramps, bursts and dips, and guided breathing was refused. The price is a low yield until the guard changes.

## Predictions, scored

19 of 24 outcomes held, 4 missed and 1 was half right.

- **Too harsh on v2:** `lag_jump`, `motion_23` and `weak_pulse_in_motion` passed.
- **Too kind:** `slow_watch_burst` failed at 6.7%. I had expected 1 to 4%.
- **Half right:** the third spectrum fixed three of the four failing shape attacks, not the slow Watch.
- **Right outcome, wrong size:** the slow and uneven Watch did worse than the 3 to 7% I gave, and v2's own 46 BPM noise did better, 0 of 1,500.

## Limits of this audit

- No person, camera, Watch or strap was involved.
- **Assumed, not measured:** how wide head movement is in a webcam signal, how far the pulse swings at a 16 to 19 s breathing cycle, and a Watch that follows rises faster than falls. The 15 s lag lies beyond the published range.
- The strap is v2's model, one unsmoothed value a second. A strap that smooths would trouble the guard less.
- The web app also wants two of three face areas to agree and refuses matching flicker in the background. Neither is modelled. Moving the head moves all three areas together, so I would not rely on them for this.
- I used v2's signal model on purpose. Two models agreeing on synthetic data says nothing about real faces.

## Reproduce

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp
export PYTHONPYCACHEPREFIX=$TMPDIR/pyc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python3 -m unittest experiments.support.lag_alignment.test_lag_v2_audit   # under a second
for f in lag shape noise samples inputs web repairs after; do
  python3 -m experiments.support.lag_alignment.test_lag_v2_audit $f
done
```

Python 3.9.6, one thread, at most 20 s of CPU time and 32 MB per family. A second run gave identical files. The `after` family joined the harness once the locked run was done and changed none of its numbers. My sessions equal v2's generator sample for sample, my counts equal v2's own accounting, and the web port equals the shipped function.

Ten unit tests are marked as expected failures. Each states something the apps need. When v3 meets one, the suite reports an unexpected success and the mark can go.
