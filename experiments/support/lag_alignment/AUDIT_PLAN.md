# Audit plan for lag alignment v2 (`5e871ea`)

**Locked December 29, 2026, before running any reviewed code or any attack.** Reviewer: Claude Opus 5.6. Builder: Gemini 4 Neon.

Until this commit I only read the code, the README and the four committed result files, did the closed-form arithmetic quoted below, and checked three facts in published papers. Results go into `AUDIT_REPORT.md`. This file will not change after the first run.

## Question

Can v2 go into `mac_app/` and `webapp/` as [README section 20](README.md#20-promotion-verdict) specifies it?

v2 is the policy the code calls `P6_hann_prior7p0_gate2p5_dual`, with the half-window floor at 0.045 and the Watch guard on the shifted 20 s window. It has four parts. Each part gets its own attacks and its own verdict.

| Part | What it does | Attacks that decide it |
|---|---|---|
| **Pairing** | Averages the Watch readings with a Hann weight over the camera window moved 7 s later | `strap_as_watch`, `slow_watch_ramp`, `lag_jump` |
| **Half-window gate** | Rejects when the two 10 s halves differ by over 2.5 BPM | All shape attacks |
| **Half-window floor** | Counts a 10 s half as a pulse when its peak holds 0.045 of the band power per BPM. It was 0.09 | All noise attacks |
| **Watch guard** | Rejects when the readings in the moved window slope over 0.25 BPM/s, span over 6 BPM or step over 4 BPM | `strap_rest`, `slow_watch_burst`, `lost_reading`, `long_gaps` |

## Decision record

- **Claim and gap.** v2 passed 6 of 6 gates and 4 of 4 stress controls on 340 synthetic trials. Those trials had lags of 4 to 10 s, swings of 14 to 26 BPM, two kinds of noise and one opportunity per received Watch reading. Nothing tested what lies outside that.
- **Closest rival.** What the apps do today: one Watch reading per camera window, a floor of 0.09 for halves and a check that each half lies within 5 BPM of the full window. v2 replaces that check. It runs on the same trials here.
- **Value.** A pass clears four changes for two apps. A failure says which of the four to hold back, and on what evidence.
- **Decisive evidence.** Wrong pairs that every v2 gate accepts, on inputs a person or a Watch can produce, counted by v2's own rules against v2's own limits.
- **Decision and bounds.** Audit only. The 11 reviewed files stay byte-identical. Synthetic signals, no person, no device, no edit to either app.

## Why I expect trouble, from the code alone

1. **The half-window gate cannot see a symmetric change.** The halves sit at 5 s and 15 s, and both give no weight to the middle of the window, where the full window has most of its weight. If the pulse dips and recovers around the middle, both halves read the same and the full window reads the dip. v2 also drops the half-against-full check that [`camera.js`](../../../webapp/public/camera.js) makes today.
2. **The committed results hint at it.** With the lower floor, wrong pairs that pass the camera gates went from 2 to 11 on short bursts, from 8 to 11 on standing up and from 15 to 41 on sharp bursts. Only the Watch guard stands behind them. After the guard, 4.2%, 6.5% and 9.5% of the accepted pairs were wrong. The README headlines the share of all opportunities instead, 0.9%, 2.1% and 2.5%.
3. **The only coloured noise tested was 46 BPM wide.** Rhythmic movement is narrower. Adults chew at [1.51 Hz, or 91 times a minute, with half of them between 1.28 and 1.59 Hz](https://pmc.ncbi.nlm.nih.gov/articles/PMC7878268/).
4. **Lag error is slope times mismatch.** At the 0.25 BPM/s that the gates allow, a lag of 0 s costs 1.75 BPM and a lag of 15 s costs 2.00 BPM. The one direct Apple Watch measurement in our briefs found [0 to 12 s](https://github.com/qxlsz/mirrxor/blob/1f12d83/docs/watch-stream-clock-drift.md).
5. **The coverage rule accepts a hole in the middle.** A centred gap of up to 10.5 s still leaves 75% of the weight. With a reading every 5 s, that is one lost reading. The rule also passes at the moment the camera window ends, when 35% of the Watch window is still in the future.

## Attacks

Unless a row says otherwise, signals follow v2's own model: a 30 Hz pulse wave with a second harmonic, white camera noise of 0.35, a Watch reading every 3.8 to 6.2 s with 0.45 BPM noise, breathing ripple of 0.8 to 0.9 BPM, and a Watch lag filter that alternates between v2's two kernels. There is one opportunity per Watch reading in the scoring zone, as in v2. Every attack has 60 trials, seeds 40000 to 40059.

A pair is **wrong** when camera and matched reference differ by over 2 BPM, as in v2.

**Pair limits:** at most 4.0% of all opportunities wrong (from V2-G4) and at most 10.0% of accepted pairs wrong (from V2-G2, the loosest limit v2 set on accepted pairs).

### Lag

| Attack | Heart rate | Source | Limits |
|---|---|---|---|
| `strap_rest` | v2's `steady_hrv_noisy` | Chest strap declared as one: lag 0, shift 0, one reading a second, 0.15 BPM noise | V2-G3: at least 75% accepted, at most 5% of accepted wrong |
| `strap_as_watch` | v2's `ramp_0p25` | Chest strap that arrives labelled as a Watch: lag 0, shift 7 s | V2-G2: at least 15% accepted, at most 10% of accepted wrong, mean error at most 1.25 BPM |
| `slow_watch_ramp` | v2's `ramp_0p25` | Watch with 15 s lag | V2-G2, the same three |
| `slow_watch_burst` | v2's `stress_adversarial_bursts` | Lag of 0 or 15 s in turn, instead of 4 or 10 s | Pair limits |
| `lag_jump` | Ramp of 0.15 to 0.24 BPM/s, up or down in turn, scored from 25 to 75 s | Lag jumps between 0 and 15 s at 50 s, in both directions in turn | Pair limits |

### Shape

Lag is 4 to 10 s, as in v2, unless stated. Pair limits apply to each.

| Attack | Heart rate | Everyday cause |
|---|---|---|
| `one_dip` | Calm, with two dips of 8 to 14 BPM that last 10 to 16 s, centred at 38 and 68 s. Scored from 25 to 80 s, like v2's bursts | A sigh or a held breath |
| `guided_breathing` | Swing of ±4 to 8 BPM with a 16 to 19 s cycle, scored from 25 to 75 s | [Square and 4-7-8 breathing](https://pubmed.ncbi.nlm.nih.gov/39864026/), 16 and 19 counts a cycle |
| `resonance_breathing` | Swing of ±5 to 10 BPM with a 9 to 11 s cycle, scored from 25 to 75 s | Six breaths a minute. In the clinical test a range of [15 BPM or more is normal](https://pmc.ncbi.nlm.nih.gov/articles/PMC5763036/) |
| `one_dip_slow_watch` | As `one_dip`, with a lag of 10 to 15 s | |
| `one_dip_uneven_watch` | As `one_dip`, with a Watch that follows a rise with 3 s lag and a fall with 15 s | |

Both breathing attacks add a second harmonic of 25% with random phase, and no other ripple.

### Noise

Each attack has 1,500 independent 20 s windows, seeds 41000 to 42499, with a calm Watch trace that passes every guard. An accepted window is a false accept.

**Cost of the new floor** is the share of windows that pass only because the floor for halves is 0.045 and not 0.09, with everything else equal.

| Attack | Camera signal | Limits |
|---|---|---|
| `white` | v2's `neg_white_noise` | V2-NC1: at most 1.0% accepted, cost at most 1.0 point |
| `motion_46` | v2's `neg_colored_motion_noise`, 46 BPM wide | V2-NC2: at most 3.0% accepted, cost at most 1.5 points |
| `motion_23`, `motion_14`, `motion_9` | The same noise with pole radius 0.96, 0.975 and 0.985, so 23, 14 and 9 BPM wide | Cost at most 1.5 points |
| `pink`, `brown` | 1/f and 1/f² noise, normalised, plus 0.30 white as in v2 | Cost at most 1.5 points |
| `weak_pulse_in_motion` | v2's low-SNR heart rate with white noise 1.0, plus the 23 BPM noise centred 12 to 30 BPM from the pulse at 0.8 to 1.4 times its strength. Watch noise 0.7 BPM | V2-NC3: at most 2.0% of all and 5.0% of accepted wrong, mean error at most 1.0 BPM |

### Samples

These use a camera window every second, as the apps do. v2 only scores windows centred on a received reading, so it never scores one centred in a dropout.

| Attack | Change | Limits |
|---|---|---|
| `lost_reading` | `one_dip` without the single reading nearest to the Watch's own low point of each dip | Pair limits |
| `long_gaps` | v2's `watch_workout_gaps` with two gaps of 12 to 15 s, scored from 25 to 85 s | V2-G6: at most 3.0% of all wrong |

**Input checks.** A damaged list must give the same answer as the clean list (sorted, each reading once, finite numbers) or a rejection. A **silent change** is an accepted pair whose clean answer is a rejection or whose reference moved by over 0.5 BPM. The limit is none. Each check uses 20 trials of v2's `short_burst_transient`, seeds 40000 to 40019. It covers v2 and the calibrated policy P7, which section 20 recommends for recovery.

| Check | Change |
|---|---|
| `late_reading` | Two neighbouring readings swapped |
| `backlog` | A block of 3 to 6 readings delivered after the next three |
| `resend` | Readings 8 to 10 s apart, each delivered twice with probability 0.5 |
| `not_finite` | One BPM that is NaN or infinite, or one time that is NaN |
| `early_call` | Only the readings dated up to the end of the camera window |

## Reading a result

Intervals are 95%. Trials are resampled whole 2,000 times. Independent noise windows use Wilson's interval.

- **PASS:** within the limit.
- **FAIL:** the whole interval is beyond the limit.
- **OPEN:** beyond the limit, but the interval reaches it.

An attack takes the worst result among its limits, and a part takes the worst among its attacks.

**Verdict**

- **HOLD** if any lag, shape, noise or sample attack is FAIL or OPEN.
- **GO WITH CONDITIONS** if only input checks fail. The report then lists the input rules the apps need.
- **GO** if everything passes.

## Reported without limits

1. **Reproduction, first.** The reviewed unit tests and the v2 run, written to scratch. If the committed numbers do not come back, I stop and report that.
2. **Blame.** Every pair attack under all four combinations of old and new floor with old and new guard.
3. **What ships today.** The apps' two pairing rules with the old floor on the same trials.
4. **Who is off.** Camera and reference, each against the true Hann-weighted heart rate.
5. **Per event.** How often one dip leaves at least one wrong accepted pair when windows come every second.
6. **Sparse readings.** Share of calm windows accepted with a reading every 8 to 10 s, a spacing [one older study found](https://github.com/qxlsz/mirrxor/blob/031b906/docs/watch-stream-workout-cadence.md).
7. **The web estimator.** The attacks that fail, through a port of `peak()` from `camera.js`, checked against the shipped function. Also what `Math.abs(null - null) <= 2.5` does when both halves fail.
8. **Repairs,** on fresh seeds 50000 to 50059 and 51000 to 52499, with no new threshold to tune:
   - **R1** keeps today's check that each half lies within 5 BPM of the full window.
   - **R2** adds a third 10 s spectrum over the middle of the window and requires all three within 2.5 BPM.
   - **R3** is R2 plus a rejection when two neighbouring readings are over 8 s apart.
   - **R4** runs the guard on 5 s means of a chest strap.

   The cost is measured on v2's `steady_calm`, `steady_hrv_noisy`, `ramp_0p25` and `stress_low_snr_cardiac`. A repair that works is a candidate for a v3 lock, not a promotion.

## Predictions

| Attack | Prediction | Confidence |
|---|---|---:|
| `strap_rest` | FAIL, under 25% accepted, because breathing alone spans over 6 BPM | 85% |
| `strap_as_watch` | FAIL, mean error 1.6 to 1.9 BPM, 20 to 40% of accepted wrong | 95% |
| `slow_watch_ramp` | FAIL, mean error 1.8 to 2.2 BPM, 35 to 65% of accepted wrong | 95% |
| `slow_watch_burst` | PASS, 1 to 4% of all wrong | 55% |
| `lag_jump` | FAIL or OPEN, 3 to 8% of all wrong | 55% |
| `one_dip` | FAIL or OPEN, 2 to 5% of all and 5 to 15% of accepted wrong | 50% |
| `guided_breathing` | FAIL, over half of the accepted pairs wrong. The gate only opens when the turning point sits in the middle, which is where the full window errs most | 80% |
| `resonance_breathing` | PASS. The full-window floor rejects the large swings | 60% |
| `one_dip_slow_watch`, `one_dip_uneven_watch` | FAIL or OPEN, 3 to 7% of all wrong | 60% |
| `white` | PASS, at most 0.1% | 97% |
| `motion_46` | PASS, 0.3 to 1.5% | 80% |
| `motion_23` | FAIL, 2 to 6% accepted, cost 1.5 to 5 points | 65% |
| `motion_14` | FAIL, 6 to 15% accepted, cost 5 to 12 points | 90% |
| `motion_9` | FAIL, 15 to 35% accepted, cost 8 to 20 points | 85% |
| `pink`, `brown` | PASS, under 0.5% | 90% |
| `weak_pulse_in_motion` | FAIL or OPEN, 1 to 4% of all wrong | 50% |
| `lost_reading` | FAIL or OPEN, 3 to 7% of all wrong | 60% |
| `long_gaps` | PASS, under 1% | 90% |
| `late_reading`, `backlog` | Silent changes in each | 80% |
| `resend` | Silent changes, because two distinct readings and a copy count as three | 85% |
| `not_finite` | v2 rejects every one. P7 accepts a NaN reference | 95% |
| `early_call` | Silent changes in over 5% of windows | 95% |
| Repairs | R2 brings the shape attacks within the pair limits and keeps v2's steady yields above V2-G3 | 70% |
| **Verdict** | **HOLD** | 90% |

If `guided_breathing` and the three narrower noises pass, the two central claims of v2 survive my strongest objections, and I will say so.

## Limits on the run

Python standard library, one thread per process, under 150 MB in total, each part under a minute. Caches and temporary files stay under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp`. No attack seed overlaps with v2's 5000 to 5019, 20000 to 20014 or 30000 to 30019. My unit tests use 6000 to 6099. The run refuses to start if a reviewed file differs from `5e871ea`, and it never writes over a committed result.
