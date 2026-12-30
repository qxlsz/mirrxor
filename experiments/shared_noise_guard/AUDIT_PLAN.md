# D6 multi-axis guard: attack plan and GO/HOLD gates

**Status:** locked before any probe ran. The guard has not been run on any new input before this commit.
**Target:** `origin/qxlsz/sprint-v04-noise-blindspot` at `7ce2ae1`, folder `experiments/shared_noise_guard/`.
**Branch:** `qxlsz/sprint-d6-noise-audit`.
**Who:** the guard was written by a Gemini agent (Gemini 4 Neon). A Claude agent (Claude Opus 5.6) attacks it. Two AI agents, no human review.

The question is whether `D6_multi_axis_guard` and its nine hard negatives may go into v0.12 or the next audit lock.

## 1. Decision record

- **Claim and gap.** D6 is reported with 0 of 1,200 false accepts, a hard-negative ROC-AUC of 0.9977, and full recall where v0.4's spatial gate reads nothing. All inputs come from generators by the same author. The first version failed, its limits were changed after looking at those failures, and the second version was tested on the same generators with new seeds. New seeds test luck, not new conditions.
- **Closest rival.** The author's own benchmark. If it is enough, my probes find nothing that it missed.
- **Value.** The author advises replacing v0.4's spatial gate with D6. A wrong rate shown to a user, or silence for a group of users, would then come from this rule.
- **Decisive evidence.** Paired synthetic windows in which one thing changes at a time, scored by the unchanged guard.
- **Bounds.** Audit only. No real faces, no training, no change to the reviewed files. Stop when every row below has run once, or is listed as not run.

## 2. What I knew before this commit

I read the whole folder, both result tables, the v0.4 source and v0.11's `contrast.py` and `adapter.py`. From the printed limits I worked out the following with vector arithmetic, without calling the guard:

- D6 keeps a colour if its angle in the POS chrominance plane is within 35° of a fixed template at 21°, so from −14° to 56°. Angles are measured from the first POS axis, G − B.
- The template is the centre of the author's own pulse generator (`R 0.28–0.42, G 1, B 0.16–0.28`). I found no measured source for it in the repository.
- The author's flicker is tilted by at most 12% per channel. That gives a chrominance share (`rho_chrom`) of at most 0.0137. The gate is 0.04, so this scenario cannot reach the gate it is meant to test. The gate opens at a tilt of 20%.
- The gate takes the absolute value of the angle. Magenta light, the opposite of the pulse colour, also passes at tilts of 23 to 35%. The first version's colour limits refused green tilts up to 32% and every magenta tilt.
- About 16% of random screen colours and 9% of random keyframe colour errors fall inside the accepted cone.
- If one of the three regions carries no pulse, `c_roi` is at most 0.667 without noise. The gate is 0.70.

One paper bears directly on the template. [Kaur, Lakshminarayanan and Saini 2026](https://doi.org/10.1364/BOE.599752) measured the pulse angle in the same plane on real faces. The medians were 96.6 ± 19.0° (UBFC-Phys at rest), 109.6 ± 9.6° (UBFC-Phys while speaking), 109.6 ± 6.0° (CMU India) and 115.5 ± 11.1° (CMU Sierra Leone). They quote 57° as the angle POS was designed for. All five lie outside D6's range. They also report that 69 to 83% of the energy at the pulse rate is a plain brightness change, with a phase that is not fixed to the colour part. This is one study with other cameras.

## 3. Verdicts

There are three ways to use this work, and each gets its own verdict.

| Use | What it means | Gates that count |
|---|---|---|
| **A. Replace** | D6 replaces v0.4's `common` gate, as README section 8.3 advises | S, P, F, I |
| **B. Extra veto** | D6 is added to v0.4's gates. It can then only withhold more | P, F1 to F3, I |
| **C. Lock** | The nine generators join the next audit lock | L |

- **HOLD** if any gate marked **H** fails.
- **CONDITIONAL-GO** if only gates marked **C** fail. Each failure becomes a named condition.
- **GO** if none fails.

*Yield* is the share of all windows that are accepted and within 5 BPM of the true mean rate. *Peak right* is the share where the guard's own spectral peak is within 5 BPM, accepted or not. It shows whether a pulse was there to read.

## 4. Spoofs: windows that must be refused

300 seeds each (31000 to 31299). **The limit is the author's own 1%: at most 3 of 300 accepted.** A true rate of 3% would pass this by luck 2% of the time, a true rate of 0.3% would pass 99% of the time. Everything not named is taken from the author's `neg_periodic_illum`: 70 to 140 per minute, strength 0.8 to 1.6%, sensor noise 0.22.

| ID | Gate | Input | Make-up | Prediction |
|---|:---:|---|---|---|
| S0 | none | Light with exactly the pulse colour | Colour from the author's pulse box, strength 0.30 to 0.75% in G | ≥ 95% accepted. No rule that sees only these nine traces can refuse it and still read a pulse. It marks the limit of the approach. |
| S1 | H | Screen or lamp light tilted to green | `[0.7, 1.3, 0.7]`, ± 0.02 each | **Fails**, ≥ 90% accepted |
| S2 | H | The opposite tilt, magenta | `[1.3, 0.7, 1.3]`, ± 0.02 each | **Fails**, 75 to 98% |
| S3 | H | Screen that pulses between two random colours | Two uniform sRGB colours, 10% channel crosstalk, screen at 5 to 50% of a room light of 2700 to 6500 K. Relative change per channel, scaled so that the largest is 1 | **Fails**, 10 to 18% |
| S4 | H | Head nod, shading only | 48 to 90 per minute, cycle lengths vary by 1 to 4%. Brightness 0.2 to 1.0% per region (gain 0.6 to 1.4, forehead inverted in half of the trials) plus white gloss of 0 to 30% of that with a random sign | Holds, ≤ 1% |
| S5 | H | Head nod across redder and paler skin | S4 plus 0.1 to 0.5% along the author's pulse colour, gain 0.5 to 1.5 and a random sign per region. More or less blood has the same colour whether it changes in time or in space | **Fails**, 2 to 8% |
| S6 | H | Harmonics of breathing | 9 to 24 breaths per minute, lengths vary by 6%, 40% in and 60% out. Brightness 0.5 to 2.0% plus 0.05 to 0.30% along the pulse colour | Holds, ≤ 1% |
| S7 | H | Video staircase like H.264 at CRF 28 | Slow drift of 0.3 to 0.9% and noise, 8 blocks per region, YCbCr steps of 2 levels (quantizer step 16 over an 8 × 8 block), blocks held while the change stays below 5/6 of a step, keyframe every 250 frames, 8-bit output | Holds, 0% |
| S8 | H | Keyframe pumping | S7 with a keyframe every 12, 15, 20, 24 or 30 frames (150 to 60 per minute). Each keyframe adds the same random YCbCr error (SD 1 level each) that fades within 2 to 6 frames | **Fails**, 3 to 10% |
| S9 | H | Smoothed sensor noise shared between regions with a delay | Author's 9-tap noise, 30 to 70% shared, region *r* delayed by *r* × 1 to 4 frames | Holds, 0% |
| S10 | H | Narrowband noise with a phase shift between regions | Author's `neg_ar2_narrow_noise` with pole radius 0.98 instead of 0.94, so the rhythm lasts 1.7 s instead of 0.5 s, and region steps of 0 to 40° | **Fails**, 1.5 to 6% |
| S11 | H | S1 on a live face | Author's `pos_moderate_snr` times S1, light at least 15 BPM from the true rate. Counted when accepted and more than 10 BPM wrong | **Fails**, ≥ 85% |
| S12 | H | S3 on a live face | As S11 with S3 colours | **Fails**, 8 to 18% |
| S13 | none | MirrXor's own dashboard halo, which beats at the displayed rate | Accent against page background, dark and light theme, otherwise S3 | ≤ 4% |

The rates for S3, S5, S8 and S12 depend on the mix of colours and strengths that I assumed. They show that a hole can be reached, not how often this happens at a desk.

For every spoof I also score the author's v0.4 proxy (`D0`) and D6 with its first-version limits, to see whether the swap or the second version opened the hole.

## 5. Stress on real pulses: windows that must be kept

200 seeds each (31000 to 31199). My builder must first reproduce the author's window exactly when nothing is changed. Each stress then changes one thing in the same window. Base is `pos_moderate_snr` unless stated.

| ID | Gate | Stress | Limit | Prediction |
|---|:---:|---|---|---|
| P0 | validity | None, `pos_clean` and `pos_moderate_snr` | Yield ≥ 95%, the author's bar | Holds |
| P1 | H | Pulse colour turned to 57°, the angle POS was designed for | Yield ≥ 90%, the author's bar for starved pulses | **Fails**, 30 to 50% |
| P2 | C | Pulse colour as measured on real faces, drawn from N(96.6, 19.0), N(109.6, 6.0) and N(115.5, 11.1) | Yield ≥ 70% each | **Fails**, ≤ 4% each |
| P3 | C | Brightness part of the pulse at 69 to 83% of its energy with any phase | Yield ≥ 90% | **Fails**, 55 to 72% |
| P4 | H | Darker skin, pulse 3 times weaker, `pos_clean` | Yield ≥ 80% and at most 10 points below its twin | Holds, 88 to 98% |
| P5 | C | Darker skin, pulse 5 times weaker, `pos_clean` | Yield ≥ 60% and at most 15 points below its twin | **Fails**, 50 to 75% |
| P6 | H | Uneven frame times: ± 8 ms, 3% of frames missing, resampled as in `pulse.resample` | Yield ≥ 90% | Holds, ≥ 97% |
| P7 | C | One movement of 2 s: v0.11's burst shape, 0.3 to 3 Hz, 1 to 4% strong, any position | Yield ≥ 70% | **Fails**, 35 to 60% |
| P8 | H | Heart rate rising or falling by 0.5 BPM per second | Yield ≥ 90% | Holds, ≥ 93% |
| P9 | C | The same at 1.0 BPM per second | Yield ≥ 70% | **Fails**, 5 to 25% |
| P10 | C | One region without a pulse (hair, beard, mask) | Yield ≥ 70% | **Fails**, 35 to 60% |
| P11 | C | Heart rate that follows breathing, ± 4 BPM at 15 breaths per minute | Yield ≥ 90% | Holds, ≥ 95% |
| P12 | H | All of the above | At most 1% of windows accepted with an error over 10 BPM | Holds, ≤ 0.5% |

- P4 and P5 use the two operating tiers of our own fairness gates (`55de4e8`, G3 and G4).
- The author's pulses never change by more than 4 BPM in 20 s, which is 0.2 BPM per second.
- Reported without a gate: 1.5 and 2.0 BPM per second (I expect ≤ 3%), ± 8 BPM at 6 breaths per minute (≤ 15%), and 3, 4 and 5 times weaker pulses on `pos_moderate_snr` (≤ 50% at 3 times).
- For weak pulses I also report what a single limit on the height of the POS peak could keep at 1% false accepts on the same windows without a pulse. It separates what D6 withholds from what noise has destroyed.

## 6. Fragility and leakage

| ID | Gate | Check | Limit | Prediction |
|---|:---:|---|---|---|
| F1 | C | Pulse 20% weaker in all five positive suites, 200 seeds | The author's own bars: 95, 95, 70, 90 and 90% | **Fails** on `pos_low_snr`, 58 to 69% |
| F2 | C | Clutter and sensor noise 20% stronger | Same | **Fails** on `pos_low_snr`, 58 to 69% |
| F3 | C | Each numeric limit moved by 20%, one at a time, both ways. Cosines move by 20% of their angle, `sub_agree` by one window | The author's bars for false accepts and recall | **Fails.** False accepts stay ≤ 1% in at least 18 of 20 cases, but 3 to 6 cases break a recall bar |
| F4 | C | One knob of each of the nine generators moved by 20% both ways, 200 seeds | ≤ 1% each | Holds |

Knobs for F4: smoothing width (7 and 11 taps), illumination tilt, coherence time, block length, jump interval, flicker tilt, region phase step.

Then, without a gate, I push the same knobs until D6 breaks: tilt 12 to 40% in both directions, pole radius 0.94 to 0.99, region phase step 10 to 90°, block length and jump interval 1 to 6 times longer, and pulse angle 0 to 110°. 100 seeds per step (32000 to 32099).

## 7. The nine hard negatives as a lock

| ID | Gate | Check | Limit | Prediction |
|---|:---:|---|---|---|
| L1 | H | `smix30/50/60` and `block_shuffle_pulse` follow v0.11's definitions | Same formulas and constants | Holds |
| L2 | H | D6 on the nine generators with fresh seeds, 300 each | ≤ 1% each | Holds, ≤ 1 of 300 each |
| L3 | C | Delete one of D6's ten conditions at a time. Does any of the nine notice? | Each deletion raises false accepts above 1% in at least one generator | **Fails**, at least 5 of 10 deletions go unnoticed |
| L4 | C | How near does each generator come to acceptance? | In each, at least 1% of trials reach 80% of D6's score limit | **Fails** for at least 4 of 9 |

If only L3 or L4 fails, the generators may join the lock as regression controls. The lock must then not be read as proof that D6 is safe.

## 8. Integrity

| ID | Gate | Check | Prediction |
|---|:---:|---|---|
| I1 | H | The author's 1,700 trials reproduce every published count | Holds |
| I2 | H | The 512 and 1024 point FFTs match a direct sum. The author only checked 32 and 64 | Holds |
| I3 | H | Fails closed: NaN or infinite colours, a window of the wrong length, a missing region, and NaN in the evidence are never accepted | **Fails** for NaN evidence, because every comparison with NaN is false, and for wrong lengths |
| I4 | H | The eleven reviewed files keep their hashes | Holds |

I also report D6's ROC-AUC with S1 to S10 as the negatives and the author's five positive suites. I expect less than 0.90.

## 9. Rules for the evidence

- S1 to S3, S11 and S12 cannot all be met together with P1 to P3 by a rule that sees only face traces, because some lights have the colour of some pulses. Failing them means that D6 needs another input, such as a background patch. It does not mean that better limits exist.
- Wrong predictions stay in the report. Probes added after seeing results are marked "added later" and do not change a verdict from HOLD to GO.
- Everything is made from seeds in `test_d6_audit.py`, which holds the generators, the probes and the regression tests. By default a test passes when the defect shows up as reported. With `D6_AUDIT_GATE=1` the same test demands the limit above, so a later guard can use the suite as its gate.
- Python standard library only, one process, one thread, below 150 MB. Temporary files go to the scratch folder named in the task.
- D0 is the author's copy of v0.4, not v0.4 itself. It has no learned weights. I say "proxy" wherever it matters.

## 10. Reviewed files (SHA-256 at `7ce2ae1`)

| File | SHA-256 |
|---|---|
| `README.md` | `6adfc2cf5d37ab6701d2462ae20f264469177a6ae0ab2b1a6b6466e2bcd096e9` |
| `RESULTS.md` | `7f8b9642a0555b586d8085ea3d0d1c90b680972129246c57656c5dfb4601be46` |
| `RESULTS_v1.md` | `556013b446b5e9a409cce8762a6fe2514f1907477d1baf8db73f687b7d0f52fa` |
| `__init__.py` | `3d88978e830aca017d332cd8b80e2f6b349ad021d2b91073b293dccbc15b36c9` |
| `discriminators.py` | `8640213243a3ef913e3ad8ba82c776b20704a1e0a38f795ff610c6060bd344f1` |
| `dsp.py` | `3512ca0bd391af92724204cc3d1c20a417f21d83f83a411586cb446b20a8a55a` |
| `results.json` | `e593b92ca1b5f4c51ce5aee028f99981228a538ac6310351e7fbd800db70dbee` |
| `results_v1.json` | `3ea9948783a9ffce97c660c2c6793d4dfb8f997f35df0e291e6b7a9ef10a9613` |
| `run_benchmark.py` | `edddfa56d62ba00e3ddfe561ce99584de958b29cbe882d5cb0da6d2ff9a93493` |
| `scenarios.py` | `d80a50065311f02e3aeb9d9e386189afd8ccff46a446570a2c62c5343090c57c` |
| `test_guard.py` | `f552f2ac75f22ff11dea5d42d512180362493934e0abb971d3f3b489df9e8117` |
