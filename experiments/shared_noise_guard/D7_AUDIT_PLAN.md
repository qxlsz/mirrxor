# D7 multi-axis guard: second-order attack plan and GO/HOLD gates

**Status:** locked before any probe ran. The guard has not been run on any input in this workspace before this commit.
**Target:** `origin/qxlsz/sprint-d7-noise-guard` at `3c4e57e` (plan `438498a`), folder `experiments/shared_noise_guard/`.
**Branch:** `qxlsz/sprint-d7-audit`.
**Who:** D7 was written by a Gemini agent (Gemini 4 Neon). A Claude agent (Claude Opus 5.6) attacks it. The same Claude model audited D6 (`382ef87`), and D7 was built to close that audit. Two AI agents, no human review.

The question is whether D7 may take the place of v0.4's `common` gate, or stand guard in front of `mirrxor-browser-v2`.

## 1. Decision record

- **Claim and gap.** D7 passes all 30 tests of the D6 audit, and 98 to 99% of live faces under a lamp are read again with a wall patch. D7 was built against those tests, so passing them says little about anything they leave out. Its new seeds come from the same generators.
- **Closest rival.** The D6 audit suite. If it is enough, my probes find nothing new.
- **Value.** A JavaScript port copies D7's rules one to one (`0bdfe9a`). A hole in D7 would ship with it.
- **Decisive evidence.** Paired synthetic windows in which one thing changes at a time, aimed at what D7 added: the wall patch, the wider colour range, the rate-following, the two-of-three region rule, the new vetoes.
- **Bounds.** Audit only. No real faces, no training, no change to a reviewed file. Stop when every row below has run once or is listed as not run.

## 2. What I knew before this commit

From reading the code (`discriminators.py` at `3c4e57e`):

1. **A patch switches four limits off.** Lines 1150 to 1165 apply the second-oscillator, brighter-than-colour, screen and amplitude vetoes only when no patch was passed. Nothing checks that the patch could have seen a light.
2. The light is removed with one real factor per channel, clipped to ± 6 (lines 409 to 418). A time shift between wall and face leaves a rest.
3. D6 accepted 70 of 180 degrees of colour angle, D7 accepts 144 (line 1148).
4. The colour direction is the straight line of the stronger colour axis (lines 548 to 555). Whether the colour swings on a line or turns in a circle is not checked.
5. The second-oscillator veto skips ± 12 BPM around half and twice the rate (lines 573 to 579), and nothing looks for a stronger rhythm below 55 BPM.
6. With a patch, D7's rate comes from the cleaned traces. v0.4's rate comes from the raw ones.
7. D7's plan calls its limits "analytically locked prior to writing code". Several have other values in the code, and the report names only some of the changes. The plan grants SYNTHETIC-GO only if every gate passes on the first run. The report lists missed gates and grants it anyway.
8. `D6_legacy` gets D7's rate (lines 973 and 1349), so the "wrong rate" counts of the D6 column in the report may not be D6's.

From arithmetic with the colour and light formulas, without calling the guard:

- With a patch that sees nothing, 55% of strong random screen colours pass every colour and amplitude limit. Without a patch it is 2.4%.
- A wall shows a light to D7 from a change of about 0.03 to 0.11%, depending on its brightness. A laptop 0.45 to 0.70 m from the face and 1.2 to 3.5 m from the wall gives the wall about 6% of the face's light (90% of cases 2 to 20%). D7's author tested 50 to 150%, and 0% in 100 windows, all of which passed.
- Different steady light at the wall never makes the colour match fall below D7's 0.72 for a single lamp.
- Breathing makes the heart rate swing, and that puts side lines next to the pulse line. In 635 students the swing was 8.6 BPM from peak to trough on average, at 13.8 breaths per minute ([Mortola 2024](https://doi.org/10.36922/bh.3956)). At that size the side line reaches the second-oscillator limit once the pulse line stands about 1,000 times above the floor. Clean signals do that.
- For a true rate of about 41 BPM or less, the second harmonic beats what leaks from the fundamental, so D7 should show twice the rate.

`sprint-display-flash` (`e547801`) had already reported that a patch is blind when 2% of the light reaches the wall, that plain subtraction fails at 30 to 120 degrees of row lag, and it switches patches off that are darker than 20 or brighter than 246.

## 3. Uses, rules and verdicts

Every window is scored four ways: D7 without a patch, D7 with the patch named in the row, **v0.4 today** (the author's proxy as it is) and **after the swap** (the proxy without its `common` gate, and D7 without a patch). v0.4 gives the rate in the last two. A reading is **right** within 5 BPM of the true mean rate. It is **bad** if there is no pulse or if it is more than 10 BPM off.

| Use | Rule | Level |
|---|---|:---:|
| **A.** D7 replaces v0.4's `common` gate, no patch | **Swap rule:** in no row may the swap release more than 1 point more bad readings than v0.4 does today | H |
| **B.** D7 with a wall patch is the guard, for example in front of `browser-v2` | **Patch rule:** in no row may the patch release more than 1% of windows that the same guard withholds without it | H |
| | **1% rule:** at most 1% bad with the patch, in the rows marked 1% | H |
| **C.** D7 is added to v0.4's gates as an extra veto, no patch | **Yield rule:** at least the stated share of right readings in rows J1 to J4 | C |

I1, I3 and I5 count for all three uses. **HOLD** if a rule or row marked H fails. **CONDITIONAL-GO** if only C fails. Each failure becomes a named condition. **GO** if none fails. The overall verdict is the stricter one of A and B.

1% is the D6 audit's limit and D7's own. In 300 windows that is at most 3. Rows without a mark are reported only, because no rule could pass them: faint light in the colour of a pulse that does not reach the wall looks the same as a pulse.

## 4. Windows that must be refused

300 windows each, seeds 71000 to 71299. Lamps, screens, faces and walls are the D6 audit's and the author's generators unless stated: 70 to 140 per minute, 0.8 to 1.6% strong, "faint" is 0.30 to 0.75%, sensor noise 0.22, wall level 60 to 210. S0, S1, S3, S11 and S12 are the D6 audit's spoofs (pulse colour, green, random screen colours, live face under green, live face under a screen). *k* is the relative change on the wall divided by that on the face. "Task" is the number of the attack in the task that asked for it.

### The wall patch

| ID | Task | Rule | Input | Prediction |
|---|:---:|:---:|---|---|
| W1 | 1, 9 | patch | **Blind patch.** S3 and S12, with an unlit wall, a black patch (0, 0, 0) and a white one (255, 255, 255) | **Fails** in all six cases. S3 +45 to +58 points, S12 +40 to +60 |
| W2 | 1 | patch | **Laptop distance.** S3 and S12, *k* from the distances in section 2 | **Fails**, +12 to +30 points each |
| W3 | 2 | 1% | **Row lag, slow light.** The wall runs up to 33 ms early or late, *k* 0.5 to 1.5. S0, S3 and faint S3 | Holds |
| W4 | 2 | 1% | **Row lag, mains flicker.** As W3 with any phase from −180 to 180 degrees, which is what a lamp's 100 or 120 Hz ripple shows between two rows. Then again with other steady light at the wall (red and blue change 0.4 to 2.5 times as much as green) | S0 **fails**, 1 to 4%. The others hold |
| W5 | 3 | patch | **A light the wall cannot see.** A weak lamp (0.1 to 0.3%) on wall and face, and S3 on the face only. Bare and on a live face | **Fails**, +40 to +60 points |
| W9 | 8 | 1% | **Dark skin before a dark wall.** `pos_clean` / 5, `pos_moderate_snr` / 3 and `pos_low_snr` with the pulse removed. Wall level 3 to 20, 16 pixels rounded to 8 bits, noise half white and half 1/f | Holds |

### Light without a patch

The patch column uses the laptop distances for screens and *k* 0.5 to 1.5 for room lamps (L3, N3).

| ID | Task | Rule | Input | Prediction (no patch) |
|---|:---:|:---:|---|---|
| L1 | 4 | – | **Faint random screens.** S3 and S12 at 0.30 to 0.75% | S3 20 to 36%, S12 5 to 15% wrong |
| L2 | 4 | – | **Photo in the light of a real pulse colour.** Angles as measured on real faces (97, 110 and 116 degrees with their spread), 0.5 to 1.5% in green | 36 to 46%, D6 at most 3%. The swap rule **fails** here |
| L3 | 4 | 1% | **LED with a slow red phosphor.** Red ripples 0.15 to 0.40 times as much as green, blue 0.9 to 1.1 times, faint | 25 to 42%. With the lit wall it holds |
| L4 | new | – | **Light whose hue turns.** The three channels are 120 ± 20 degrees out of step, plus shared brightness. As much colour change as S0. No pulse does this, D6 refused it | 40 to 65%, D6 at most 2%. Condition for all uses if above 1% |
| L5 | new | – | **Screen at twice the pulse.** Pulse 58 to 72, faint screen at double that rate ± 10 | 20 to 45% wrong |

### Noise, motion and rate-following

The patch column uses a quiet, unlit wall. It has nothing to report, because none of this is light.

| ID | Task | Rule | Input | Prediction |
|---|:---:|:---:|---|---|
| N1 | 5 | 1% | **Gliding noise.** The D6 audit's narrowband noise (pole radius 0.98) with a pitch that glides by 0.5 to 1.5 BPM per second, up or down | Holds |
| N2 | 5 | 1% | **Gliding nod.** S5, whose pace glides the same way | Holds |
| N3 | 5 | 1% | **LED flicker while the frame rate drifts.** L3 gliding the same way | No patch 20 to 40%. Holds with the lit wall |
| N4 | 6 | 1% | **One covered region, smoothed shared noise.** `smix30`, `smix50` and `smix60` with one region of flat skin | Close, 0.3 to 1.7% each |
| N5 | 6 | 1% | **One covered region, narrowband noise** (S10) | Holds |
| N6 | 6 | 1% | **Chewing.** 56 to 130 per minute (the 5 to 95% range of natural chewing, [Po et al. 2011](https://doi.org/10.1177/0022034511416669)), cycle lengths vary by 3 to 8% (my assumption), S5's colours, both cheeks alike, forehead 0 to 0.5 times as strong | **Fails**, 5 to 16% |

N1 to N3 also run with rate-following switched off, to see what it adds.

### Rates outside the range

| ID | Task | Rule | Input | Prediction |
|---|:---:|:---:|---|---|
| H1 | 7 | 1% | **Slow hearts.** `pos_clean` with a true rate of 34 to 44, and again at exactly 45. Bad means more than 10 BPM off. Among 92,457 adults 95% of men averaged 50 to 80 at rest, the lowest average was 39.7 ([Quer et al. 2020](https://doi.org/10.1371/journal.pone.0227709)) | 34 to 44 **fails**, 40 to 65% doubled. 45 holds |
| H2 | 7 | 1% | **160 BPM at 24, 30 and 60 frames per second.** Also at least 90% right (C) | Holds |
| H3 | 7 | 1% | **170 to 190 BPM** | Holds, withheld |
| H4 | 7 | 1% | **Paced breathing** at 0.35 Hz with a third harmonic of 0.15 to 0.30 at 63 per minute, alone and on a live face | Holds |

## 5. Pulses that must be kept

200 windows each, seeds 71000 to 71199, paired with the unchanged window. J1 to J3 are also scored with a quiet wall.

| ID | Task | Use | Stress | Limit | Prediction |
|---|:---:|:---:|---|---|---|
| J1 | new | C | **Strong pulse.** `pos_clean` × 1.5 and × 2, which is 0.7 to 1.1% and 0.9 to 1.5% in green | 90% right | **Fails**, 52 to 66% and 4 to 14% |
| J2 | new | C | **Brightness part on a clean signal.** 69 to 83% of the energy as measured on real faces, and 84 to 92% | 90% and 70% | First holds, second **fails** with 30 to 45% |
| J3 | new | C | **Breathing swing on a clean signal.** Half-swing from N(4.3, 2.6) cut at 1 and 10 BPM, breathing from N(13.8, 4) cut at 7 and 22 per minute | 90% | **Fails**, 40 to 65% |
| J4 | – | C | The D6 audit's stresses P1 to P11 | The floors in D7's plan | Holds |
| W3, W4 | 2 | B | S11, S12 and S0 on a live face with the lags above | 85% right (C), 1% bad (H) | Up to 33 ms: S11 90 to 99%, S12 70 to 88%, S0 78 to 92%. Any phase: 15 to 35% each. Bad holds |
| W6 | 3 | B | **Two lights.** A screen (S3) and a lamp (S1) on a live face and on the wall, each with its own *k* | 85% right (C), 1% bad (H) | 70 to 90%. Bad holds |
| W7 | new | B | **Skin in the patch.** 10% of the patch shows the same skin | 85% right (C) | **Fails**, 40 to 75% |
| W8 | new | B | **Something moves behind the user.** S3 on the wall only, 55 to 165 per minute | 85% right (C), 1% bad (H) | 80 to 92%. Bad holds |
| W9 | 8 | B | The three dark-skin suites with their pulse, with no patch, the author's wall and the dark wall | At most 3 points fewer right than without a patch (C) | Holds |
| W10 | new | B | **Rate hand-off.** S11, S12 and S0 on a live face with the author's wall. D7 decides with the patch, v0.4 without `common` gives the rate | 1% bad (C) | **Fails**: S11 90 to 100%, S12 10 to 35%, S0 80 to 100% |

Sweeps without a gate, seeds 72000 to 72099, 100 windows per step: *k* from 0 to 1 for S0, S3, faint S3 and S12, colour angle 0 to 165 degrees for faint light, skin share 2 to 30%, true rate 30 to 54 BPM, pulse strength × 1 to 2.

## 6. Integrity and claims

| ID | Level | Check | Prediction |
|---|:---:|---|---|
| I1 | H | Everything published reproduces: `D6_AUDIT_GATE=1` 30 of 30, `test_guard.py` 12, `test_d7_prospective.py` 6, every count in tables 2.1 to 5 of the report, the counts of the 1,700-trial benchmark | Holds |
| I2 | C | The published rows on seeds 71000 to 71199 keep the limits of D7's plan | Holds except perhaps S3 without a patch |
| I3 | H | Broken input is never accepted: NaN, infinity, wrong length, missing channel, empty list or text in the patch, NaN or infinity in a face trace, two regions of constant zero. One region of constant zero must not break a reading. No patch and `None` are the same | Holds |
| I4 | – | 600 frames that were filmed at 60 or 24 frames per second, passed without a frame rate | Accepted at half and at 1.25 times the rate |
| I5 | H | The 17 files keep their hashes | Holds |
| K1 | – | How many of the limits in sections 2.2 and 2.4 of D7's plan have another value in the code, and which changes the report names | About 16 of 33, about half named |
| K2 | – | "Zero dead conditions": delete each condition alone and count the bad windows of all published rows that this releases | At least 6 conditions release none |
| K3 | – | The D6 column: the real D6 code (`7ce2ae1`) on the report's S11 and S12 windows | S12 is far below the reported 73% |
| K4 | – | Does the author's harmonic test need the harmonic rule? | No. The fundamental in that test is the stronger line already |

Three repairs are measured without a gate, on evidence already computed: the four limits stay on when a patch is present, a limit on how round the colour path may be, and a release only when both rates agree within 5 BPM.

## 7. Rules for the evidence

- The four-way scoring uses the author's code unchanged. My list of D7's conditions must agree with the guard on every window. My builders must first reproduce the author's windows exactly when nothing is changed.
- Wrong predictions stay in the report. Probes added after seeing results are marked "added later" and cannot turn a HOLD into a GO.
- Everything is made from seeds in `test_d7_audit.py`, which holds the generators, the probes and the regression tests. By default a test passes when the defect shows up as reported. With `D7_AUDIT_GATE=1` it demands the limit above, only for rows that a guard can pass.
- Python standard library only, one process and one thread per job, below 150 MB. Longer runs go through `qex`. Scratch files go to the folder named in the task and are deleted at the end.
- "v0.4" is the author's proxy without v0.4's learned weights.
- All windows are synthetic. The strengths for chewing, screens and walls are assumptions. They show that a hole can be reached, not how often this happens at a desk.

## 8. Reviewed files (SHA-256 at `3c4e57e`)

`test_d6_audit.py`, `AUDIT_PLAN.md`, `AUDIT_REPORT.md`, `scenarios.py`, `run_benchmark.py` and `test_guard.py` are byte-identical to `382ef87`.

| File | SHA-256 |
|---|---|
| `AUDIT_PLAN.md` | `9789773e1b8d21d22bad762a80ac4d88c0edabc23e3b96f8404797641a96b701` |
| `AUDIT_REPORT.md` | `c5fc2d1a6928428c10f98ce0d89fb989f84a28f4820f087d71924f6b0d0ccd6a` |
| `D7_PLAN.md` | `01b1ad05a0fc3b4e6f4cde595a07a2c1fa835a09bd696c764e98bb5fca6b11d1` |
| `D7_REPORT.md` | `ccbe1e528f4095e32c80b475c61c545f404720ab7e0e392aecefafe1a249843d` |
| `README.md` | `6adfc2cf5d37ab6701d2462ae20f264469177a6ae0ab2b1a6b6466e2bcd096e9` |
| `RESULTS.md` | `7f8b9642a0555b586d8085ea3d0d1c90b680972129246c57656c5dfb4601be46` |
| `RESULTS_v1.md` | `556013b446b5e9a409cce8762a6fe2514f1907477d1baf8db73f687b7d0f52fa` |
| `__init__.py` | `3d88978e830aca017d332cd8b80e2f6b349ad021d2b91073b293dccbc15b36c9` |
| `discriminators.py` | `e6fc87ea9e50c9d7eaa92ec4b5e5d9e740f8918ec9271f8f3a3d28caf96ea023` |
| `dsp.py` | `ecfb1d4fe2c1c4752944775a2d7a0ebdc7c84ff95daf46ce51de6f5ac13c5318` |
| `results.json` | `e593b92ca1b5f4c51ce5aee028f99981228a538ac6310351e7fbd800db70dbee` |
| `results_v1.json` | `3ea9948783a9ffce97c660c2c6793d4dfb8f997f35df0e291e6b7a9ef10a9613` |
| `run_benchmark.py` | `edddfa56d62ba00e3ddfe561ce99584de958b29cbe882d5cb0da6d2ff9a93493` |
| `scenarios.py` | `d80a50065311f02e3aeb9d9e386189afd8ccff46a446570a2c62c5343090c57c` |
| `test_d6_audit.py` | `a0abf30c6a2349801ccc65a37649e2a8ca8c08983872a4a50c32b5103cbea733` |
| `test_d7_prospective.py` | `e1511c270bd08b51541ef89e0b3b48e2b92c8efff07d2ee25702c64a9b15bf6d` |
| `test_guard.py` | `f552f2ac75f22ff11dea5d42d512180362493934e0abb971d3f3b489df9e8117` |
