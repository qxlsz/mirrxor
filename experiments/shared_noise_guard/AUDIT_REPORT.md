# Audit of `D6_multi_axis_guard` (`7ce2ae1`): hold

**Do not put D6 into v0.12 yet.** Its published numbers are real. All 1,700 trials came back exactly, and the nine hard negatives stay at 0 accepts on 2,700 new windows. But D6 takes coloured light for a pulse, and it stays silent on several kinds of ordinary pulse. Eight of the twelve spoofs that it had to refuse get through.

| Use | Verdict | Decided by |
|---|---|---|
| **A.** D6 replaces v0.4's `common` gate | **HOLD** | Eight spoofs, the pulse colour (P1) and unchecked input (I3) |
| **B.** D6 is added as an extra veto | **HOLD** | P1 and I3 |
| **C.** The nine negatives join the next audit lock | **CONDITIONAL-GO** | Fine as regression controls. Passing them does not show that a guard is safe (L3, L4) |

All windows are synthetic. The [plan](AUDIT_PLAN.md) with every limit and prediction was pushed as `cd2c375` before the guard saw any of them. The eleven reviewed files are unchanged. D6 **reads** a window when it accepts it with a rate within 5 BPM of the truth. The **v0.4 proxy** is the author's copy of v0.4's gates, without its learned weights. "Added later" marks checks that were not in the plan.

## What went wrong

1. **Coloured light reads as a pulse.** Take flicker that is 30% stronger in green and 30% weaker in red and blue, or the reverse, which is magenta. D6 accepts both in 300 of 300 windows. On a live face it then reports the lamp's rate instead of the pulse, again 300 of 300. With random screen colours it is 15% of windows. The author's flicker is tilted by at most 12% and the gate opens at 20%, so the benchmark could not show this.
2. **The pulse colour is assumed, not measured.** D6 only accepts colours within 35° of the centre of the author's own pulse generator. I found no measurement behind that centre. [One study of real faces](https://doi.org/10.1364/BOE.599752) reports medians of 97 to 116°, where D6 reads 0 to 2.5% of windows. Its own spectral peak was right in 92 to 100% of them. This is open, not settled: [our own optical model](#pulse-colour) puts common lights inside the range, and I found no measurement from our cameras.
3. **It goes silent when the heart rate moves.** At 0.5 BPM per second D6 reads every window. At 1.0 it reads 0 of 200, although its peak is right in all 200 and the v0.4 proxy reads 196. The author's pulses never change faster than 0.2. Our evaluation videos are filmed after exercise, where I expect falling rates.
4. **One covered region silences it.** When one of the three regions carries no pulse, for example a forehead under hair, D6 reads 15% of windows and the proxy 99%. `c_roi` cannot exceed 0.667 when one region has no pulse, and the limit is 0.70. v0.4 uses 0.40 for the same quantity.
5. **Weak pulses are dropped long before they are lost.** The task names 3 to 5 times weaker for dark skin. On the author's moderate signal D6 then reads 43%, 14% and 2% of windows. One limit on the height of the spectral peak would keep 95%, 77% and 53%, at 1% false accepts on the same windows without a pulse.
6. **It trusts its input.** A 140 BPM pulse filmed at 60 frames per second is accepted as 70 BPM, because neither length nor frame rate is checked. A 30 s window passes as well. If the evidence contains NaN, every limit counts as met.
7. **The nine negatives test three of D6's ten conditions.** Delete any one of the other seven and the nine still get 0 accepts. The pulse colour angle is one of those seven.

## What holds

- **Noise.** D6 is much better than the v0.4 proxy here. Narrowband noise falls from 260 to 8 accepts of 300, delayed smoothed noise from 71 to 0, shading from a nodding head from 23 to 0.
- **The original goal.** The two suites that v0.4's spatial gate cannot read are read in 200 and 199 of 200 new windows.
- **No wrong rate on a real pulse.** Across 4,400 windows with a pulse and no lamp, D6 never released a rate more than 10 BPM off. The proxy did in up to 10 of 200 windows with the weakest pulses.
- **Ordinary trouble.** Uneven frame times, a 2 s movement, a heart rate that follows breathing, and a clean pulse 3 times weaker all keep at least 95%.

## What has to change

1. **Add a patch that is not skin,** and withhold the reading when it carries the same rate. No limit on three face regions can do this. Light in exactly the pulse colour passes 300 of 300 times (S0). `sprint-display-flash` (`e547801`) has a synthetic prototype, and `sprint-screen-glow-gate` has a plan. The prototype's own report says that it is blind when the light reaches the face but not the background. I have not tested either.
2. **Measure the pulse colour on FIT windows** before colour may withhold anything. One pass is enough, with counts only: the angle at the contact rate in every window that v0.4 reads. Until then leave `cos_bvp2` out. That costs nothing on the nine negatives and lets about 8 points more of the random screen colours through.
3. **Replace `a_long` with a test that follows the rate.** It compares the window with itself up to 5 s later, which fails when the rate drifts and when the pulse is weak. It is also the only limit without room: 20% higher breaks the recall bar, 20% lower lets phase jumps in.
4. **Let two of three regions decide.**
5. **Check the input.** Require 3 × 3 × 600 finite values and a stated frame rate, and write the comparisons so that NaN fails.
6. **Extend the lock.** Add S1, S2, S3, S5 and S11 as negatives and P1, P2, P3, P9 and P10 as positives. Otherwise the next guard can pass with the same faults. The `browser-v1` plan (`bf0b32f`) already uses the nine as its false-accept gate, so this concerns it too.

Putting v0.4's `common ≤ 0.90` back beside D6 is not a safe stopgap, because it only blocks strong light. When the light is as weak as a pulse, green still passes in 111 of 300 windows, magenta in 43 and random screen colours in 29. The v0.4 proxy on its own accepts 111, 43 and 178, so v0.4 needs item 1 as well (added later).

Until item 1 is done, nothing on our screens should pulse in green or yellow during a camera reading. A page that pulses between black and green passed in 65 of 100 random room lights, and with yellow in 16. White, red, pink, purple, blue and teal never passed (added later). The dashboard halo is red.

## Spoofs

300 windows each, at most 3 may pass. For the live faces I count readings more than 10 BPM off. "First version" applies the limits of `094fd5f` to the same evidence. The real code of that commit decided the same way on 560 windows that I compared. "In the chain" is use A as the README proposes it: v0.4's other gates stay and only `common` is replaced (added later).

| ID | Input | D6 | First version | v0.4 proxy | In the chain | Result |
|---|---|---:|---:|---:|---:|---|
| S1 | Green light, 30% tilt | **300** | 1 | 0 | **300** | **FAIL** |
| S2 | Magenta light, 30% tilt | **300** | 0 | 0 | **300** | **FAIL** |
| S3 | Screen, random colours | **44** | 30 | 1 | **44** | **FAIL** |
| S4 | Nod, shading only | 0 | 0 | 23 | 0 | holds |
| S5 | Nod across redder skin | **24** | 11 | 27 | **21** | **FAIL** |
| S6 | Harmonics of breathing | 0 | 0 | 0 | 0 | holds |
| S7 | Video staircase like CRF 28 | 0 | 0 | 0 | 0 | holds |
| S8 | Keyframe pumping | **21** | 13 | 0 | 0 | **FAIL**, caught in the chain |
| S9 | Smoothed noise, delayed between regions | 0 | 0 | 71 | 0 | holds |
| S10 | Narrowband noise, shifted between regions | **8** | 6 | 260 | **8** | **FAIL** |
| S11 | Live face under S1 | **300** | 28 | 0 | **298** | **FAIL** |
| S12 | Live face under S3 | **33** | 26 | 5 | **39** | **FAIL** |
| S0 | Light in exactly the pulse colour | 300 | 300 | 204 | 300 | no gate, shows the limit |
| S13 | Dashboard halo, if it were this bright | 3 | 0 | 0 | 3 | no gate |

- The 95% intervals: 0 of 300 means at most 1.2%, 8 means 1.2 to 5.2%, 24 means 5.2 to 11.7%, 44 means 10.9 to 19.2%.
- The second version opened S1 and S2. To save weak pulses it lowered the chrominance limit from 0.06 to 0.04, loosened `cos_bvp3` from 0.85 to 0.65 and dropped `delta_cos`.
- In S12, D6 also gives 183 right readings. The proxy gives 42 right and 5 wrong, so the share of wrong readings is similar, 15% and 11%.
- The ROC-AUC against S1 to S10 is still 0.968, although every S1 and S2 window passes. An AUC near 1 does not show that a guard is safe.

## Real pulses

200 windows each, paired with the author's own window. "Peak right" counts windows whose spectral peak was right, accepted or not.

| ID | Stress | D6 reads | Peak right | v0.4 proxy reads | Limit | Result |
|---|---|---:|---:|---:|---:|---|
| P0 | None, clean and moderate | 100%, 100% | 200, 200 | 189, 196 | 95% | valid |
| P1 | Pulse colour at 57°, which POS was designed for | **36%** | 200 | 197 | 90% | **FAIL** |
| P2 | Colour of real faces: UBFC-Phys, India, Sierra Leone | **2.5%, 0%, 0%** | 193, 200, 184 | 186, 188, 166 | 70% | **FAIL** |
| P3 | Brightness part of 69 to 83%, any phase | **71%** | 200 | 196 | 90% | **FAIL** |
| P4 | 3 times weaker, clean | 100% | 200 | 197 | 80% | holds |
| P5 | 5 times weaker, clean | **71%** | 200 | 190 | 15 points below twin | **FAIL**, 29 points |
| P6 | Uneven frame times | 100% | 200 | 195 | 90% | holds |
| P7 | One movement of 2 s | 95.5% | 200 | 148 | 70% | holds |
| P8 | Rate changes by 0.5 BPM per second | 100% | 200 | 197 | 90% | holds |
| P9 | Rate changes by 1.0 BPM per second | **0%** | 200 | 196 | 70% | **FAIL** |
| P10 | One region without a pulse | **15%** | 200 | 198 | 70% | **FAIL** |
| P11 | Rate follows breathing, ± 4 BPM | 100% | 200 | 196 | 90% | holds |
| P12 | Readings over 10 BPM off, all rows | 0 | | | 1% | holds |

Without a gate: 0% at 1.5 and 2.0 BPM per second, 0% with slow breathing at ± 8 BPM, 95% for a clean pulse 4 times weaker. Between 0.5 and 1.0 BPM per second the reading fades from 87% at 0.7 to 4% at 0.9 (added later).

### Pulse colour

D6 accepts angles from −14° to 56° in the chrominance plane of POS.

| Source | Angle | D6 reads |
|---|---:|---:|
| Author's generator | about 21° | 100% |
| Our optical model (`ee6c68f`): daylight, MacBook display | 33°, 49° | 92%, 96% |
| Same model: 2700 K lamp, blue dark-mode screen, cheap cool LED | 51°, 7°, −6° | 83%, 82%, 45% |
| Measured under a halogen lamp, `[0.33, 0.77, 0.53]` | 57° | 38% |
| Measured on real faces, three groups | 97°, 110°, 116° | 2.5%, 0%, 0% |

The model and the measurements disagree, and neither comes from our cameras. The loss under the cheap LED is mostly due to `a_long`, not to the angle. The rows for the optical model and the halogen lamp were added later.

## Small shifts and tuning to the generator

| ID | Check | Result |
|---|---|---|
| F1 | Pulse 20% weaker | **FAIL.** `pos_low_snr` drops from 79% to 54.5%, limit 70%. The other four suites keep at least 99% |
| F2 | Clutter and noise 20% stronger | **FAIL.** `pos_low_snr` 59.5% |
| F3 | Each limit moved by 20%, both ways | **FAIL**, only through `a_long`. Higher: `pos_low_snr` 63%. Lower: `neg_phase_jump_bvp` accepted in 1.3%. The other nine limits have room |
| F4 | One knob of each generator moved by 20% | **FAIL** by one window. Phase jumps 20% further apart pass in 3 of 200. The other 17 cases give 0 |

Signs that D6 is fitted to its generators:

- The reference colour is the exact centre of the generator's colour range.
- The chrominance limit of 0.04 was set to clear flicker that sits "at `< 0.015`" by construction.
- The changes for the second version were chosen from the failures of the first, then tested on the same generators with new seeds.
- With the same amount of noise but a 1/f spectrum, `pos_low_snr` falls from 79% to 61% (added later).

The limits break where the generators stop. Shuffled blocks pass in 3% of windows when they are twice as long and in 34% at six times. Phase jumps pass in 6% and 51%. Regions may lag each other by up to 30° (88% pass), which a real pulse needs too.

## The nine negatives as a lock

| ID | Check | Result |
|---|---|---|
| L1 | Shared noise and block shuffle follow v0.11 | holds, same formulas and constants |
| L2 | D6 on 300 new windows each | holds, 0 of 2,700 (at most 0.14%) |
| L3 | Does deleting a condition show? | **FAIL.** Only `a_long`, `rho_chrom` and `c_roi` are noticed |
| L4 | Does each generator come near the limit? | **FAIL.** In seven of nine, fewer than 1% of windows reach 80% of the score limit |

`local_snr` was added to stop phase jumps. On these nine generators it changes nothing.

## Integrity

- **I1 holds.** Every published count, rate, error and AUC reproduces. The author's limit of 20 s depends on how busy the machine is: the same run took 16, 18 and 21 s here.
- **I2 holds.** The 512 and 1024 point FFTs match a direct sum to 2 × 10⁻¹⁵.
- **I3 fails** for a 30 s window, for 60 frames per second and for NaN in the evidence. NaN or infinite colours, a 10 s window and a missing region are refused, the last two by a crash.
- **I4 holds.** All eleven hashes match.

The README leaves out that four of its own locked predictions for the second version missed: 81% instead of at least 85% on `pos_low_snr`, 28% instead of 30 to 45% for the proxy on `smix30` and on `smix50`, and 46% instead of 15 to 40% on `block_shuffle`.

## Where my predictions were wrong

- **P7:** I expected 35 to 60%. D6 reads 95.5% through a 2 s movement.
- **P9 and P10:** I expected 5 to 25% and 35 to 60%. They are 0% and 15%.
- **F1:** worse than the 58 to 69% I expected. **F3:** I expected three to six broken recall bars, there is one. **F4:** I expected it to hold.
- **S2 and P4:** 100% each, above my ranges.
- **ROC-AUC:** I expected less than 0.90, it is 0.968.

## Limits of this audit

- The stressed pulses are built on the author's own signal model. If its noise is unrealistic, so are my numbers for real pulses.
- The rates for S3, S5, S8 and S12 depend on the mix of colours and strengths I assumed. They show that a hole can be reached, not how often this happens at a desk.
- The real v0.4 was not run, only the proxy.
- The real-face angles come from one study with other cameras. I drew them from normal distributions with the spread printed there.
- Not tested: real faces, a real encoder, and heart rates outside 58 to 152 BPM.
- The guard was written by one AI agent and audited by another. No human has reviewed either.

## Reproduce

Python 3.9 or newer, standard library only, one process, about 35 MB.

```sh
python3 experiments/shared_noise_guard/test_d6_audit.py                    # 30 tests, about 12 s
D6_AUDIT_GATE=1 python3 experiments/shared_noise_guard/test_d6_audit.py    # as a gate, 17 fail on 7ce2ae1
for g in integrity spoofs pulses weak fragility knobs lock sweeps later chain; do
  python3 experiments/shared_noise_guard/test_d6_audit.py --probe $g       # full size, about 11 minutes in total
done
```

By default a test passes when the defect shows up as reported. With `D6_AUDIT_GATE=1` it demands the limit from the plan, so the next version can use the suite as its gate. As a check on the suite itself, a guard that refuses everything fails nine of these tests, and one that accepts everything fails twelve.
