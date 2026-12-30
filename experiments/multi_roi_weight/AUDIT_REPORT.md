# Audit of multi-ROI quality weighting (`9683594`): hold

**Do not wire `soft_quality_7tile` into `mac_app/` or mirrxor.com yet.** Its published numbers are real, every one came back exactly. But of the 51 attacks with a hard limit in the locked [plan](AUDIT_PLAN.md), 18 clearly miss it, 2 miss it narrowly and 31 hold. One clear miss is enough for **HOLD**.

A reading is **wrong** here when it is shown and over 10 BPM off. Without a pulse in the window, every reading shown is wrong. **Yield** is the share of all windows that show a reading within 5 BPM.

1. **Light on two tiles is read as a heart rate.** With no pulse at all, 99% of windows show one. The benchmark lights exactly one tile and gives its neighbours nothing. Only then does the rule hold, at 0.5%. If the neighbours get 1% of the light it is 34.5%, at 5% it is 100%.
2. **On dark skin a small disturbance wins.** The same light on two tiles gives 0% wrong readings on the author's light face and 64.5% on the author's dark face. Slight jaw movement goes from 0% to 97%, reflections in glasses from 0.5% to 67.5%. The benchmark never combines dark skin with a disturbance.
3. **Smooth noise still passes.** The known blind spot of v0.4 shows a reading in 7 to 8% of windows, narrower noise in 18.5%. The web app today shows 0% and 3%.
4. **The benchmark could not find this.** No disturbance in it covers more than two tiles, which is exactly what the coherence factor tolerates. I gave the three shadowed tiles of `S06` one common noise wave instead of three separate ones and changed nothing else. On the same 200 seeds yield fell from 68% to 4%, and wrong readings rose from 0% to 11.5%.

Three of these rest on nothing I made up. `pair_empty` is the author's own light on two tiles instead of one, `smix30` to `smix60` are the project's own noise recipe, and `s06_shared` is the author's own scenario. Each alone gives HOLD.

A repair looks within reach. Letting the tiles vote on the true size of the swing took every pair, trio and soft-edge row without a pulse to 0% on fresh seeds, and raised the yield on dark skin. It needs its own plan first, see [From HOLD to GO](#from-hold-to-go).

## What holds

- **On the author's light face** the rule is safer than the web app. Light on two or three tiles, glasses, jaw movement and talking give 0 to 4% wrong readings, against 9 to 93%. Only chewing that reaches the temples breaks through, 67% against 81%.
- **When a weak pulse is the only problem, it falls silent.** Dark skin, JPEG blocks, white-balance steps, changing heart rates, late or fading pulses and exposure ticks gave 3 wrong readings in 2,800 windows.
- **The yield on dark skin is real in the simulator.** On 200 new seeds it is 93% (`S05`) and 68% (`S06`), where uniform averaging gets 1 to 4% and the best single tile 38 to 54%.
- **Two or three clean tiles are enough** when the others carry separate noise, 100% yield. If one moving shadow covers five tiles, yield falls to 24% and 7.5% are wrong.
- **The four measured gates are not a lucky draw.** G1 to G4 pass on 100 new seeds per scenario and with each of 12 changes to the limits.

The first of these depends on a strong pulse. At 75% of the author's strength, light on three tiles goes from 1% to 51% wrong. At 50%, slight jaw movement goes from 0% to 48%. The author's pulse moves green by 0.48%. Our screen-light plan (`2623d60`) uses 0.29 to 0.36% for medium skin. I added this check after the locked run, so it does not count toward the verdict.

## What ships today

The README compares with a "Current MirrXor Baseline" that pools all regions and applies the benchmark's own loose limits. Neither app uses those limits, and the web app does not pool. The README says the current baseline accepts 100% of `S08` and locks onto the flicker in 96.7% of `S07`. Both apps' own code shows nothing in either.

Each cell gives wrong readings, then yield, in %. The first seven rows are the author's 30 windows per scenario, the others 100 locked windows. Bold marks the clearly less safe of the new rule and the web app.

| Windows | New rule | Web app | Mac app, POS rule |
|---|---:|---:|---:|
| `S01` clean | 0 / 100 | 0 / 100 | 0 / 0 |
| `S02` to `S04` shadow, glare, one cheek moving | 0 / 100 | 0 / 1 | 0 / 0 |
| `S05` dark skin | 0 / 100 | 0 / 0 | 20 / 27 |
| `S06` dark skin and shadow | 0 / 73 | 0 / 0 | 0 / 0 |
| `S07` one lit tile, pulse | 0 / 100 | 0 / 0 | 0 / 0 |
| `S08` one lit tile, no pulse | 0 | 0 | 0 |
| `S09` white noise, no pulse | 0 | 0 | 20 |
| `pair_empty`, no pulse | **99** | 32 | 28 |
| `edge_5`, no pulse | **100** | 55 | 4 |
| `smix50`, no pulse | **7** | 0 | 49 |
| `ar2_shared`, no pulse | **25** | 3 | 79 |
| `pair_face`, light face | 0 / 100 | **32** / 0 | 17 / 0 |
| `trio_face`, light face | 4 / 96 | **75** / 0 | 25 / 0 |
| `jaw_mild`, light face | 0 / 100 | **60** / 0 | 0 / 18 |
| `pair_dark` | **62** / 5 | 32 / 0 | 12 / 0 |
| `edge_5_dark` | **54** / 13 | 3 / 0 | 15 / 0 |
| `glasses_dark` | **64** / 22 | 26 / 0 | 66 / 4 |
| `jaw_mild_dark` | **96** / 0 | 40 / 0 | 35 / 0 |

- **The gain in yield is large. The gain in safety stops at the light face.** In 9 of the 52 locked rows the new rule is over 2 points safer than the web app, 8 of them on the light face. In 19 rows it is over 2 points less safe. Twelve of those have no pulse and six are on dark skin.
- The Mac column says little about yield. The simulator's clean faces are more uniform than the Mac app accepts, so it refuses all of `S01`.
- The web rule ran without a background trace, so its check for light in the frame margins never fired.

**A side finding, outside this review.** The Mac app's POS rule shows a reading in 59 of 200 of the author's pure-noise windows, and is wrong in 58 of 200 dark-face windows. This is simulated and leaves out the app's check for frozen pictures, but it deserves its own test on recordings.

## From HOLD to GO

Turning the existing limits does not help. Of 24 combinations of SNR limit, veto limit and supporters, two keep all seven null rows I tried at 2% or less. They leave 18 to 19% yield on `S05` and 0% on `S06`. A plain majority rule, four tiles that each show the rate, brings the light rows down to 0 to 9% but cuts yield from 94% to 68% on `S05` and from 75% to 20% on `S06`.

**Build**

1. **Let the tiles vote on true size.** A pulse has about the same size in every patch of skin, a stray light does not. The rule scales every trace to the same strength first, so it cannot see this. For each tile, take the part of its unscaled swing at the chosen rate that is in step with the weighted sum of all tiles, and compare it with that sum.
   - It votes **for** the reading if it reaches 30% of the sum.
   - It votes **against** if it does not, although its own noise at that rate is below the same 30%.
   - Otherwise it abstains.
   - Show the reading only with at least two votes for, and at least twice as many for as against.
2. **Give no weight to a tile that swings by over 1% RMS.** The author's strongest pulse reaches 0.28%, the author's flicker 1.9 to 4.1%. Such a tile still votes. One side effect needs care: dropping the lit tile lets faint light on its neighbours through. In `edge_5_dark` the votes alone leave 0% wrong, with this step it is 9 to 11%. An untested idea is to refuse when a dropped tile holds most of its power at the chosen rate.
3. **Ask for a clear winner, as the web app does.** The peak beats every rival over 10 BPM away by 1.6 times, and each half of the window peaks within 6 BPM of it.
4. **Keep the guards that ship.** White-balance steps, colour jumps and light in the background. The new function has none of them.
5. **Add what colours cannot show.** A background patch for light on most of the face, jaw and head movement for chewing. Both exist only as prototypes on unmerged branches (`923f375`, `1b43878`).
6. **Repair the benchmark.** Disturbances shared by three or more tiles, lights with soft edges, every disturbance on the dark face too, pulses at 50 to 75% strength, and a noise level measured on real recordings.

**What steps 1 to 3 did** on 100 fresh windows per row, seeds 63000 to 63099. Wrong readings, then yield, in %.

| Row | As reviewed | Steps 1 to 3 |
|---|---:|---:|
| `pair_empty`, `pair_empty_faint`, `trio_empty`, `edge_5` | 98 to 100 | **0** |
| `trio_face` | 3 / 97 | 0 / 100 |
| `one_dark` | 0 / 51 | 0 / **93** |
| `pair_dark` | 69 / 6 | **0 / 78** |
| `s06_shared` | 7 / 9 | **0 / 75** |
| `two_clean_shared` | 8 / 18 | **0 / 100** |
| `jaw_mild_dark` | 97 / 0 | 2 / 0 |
| `smix30`, `smix50`, `smix60` | 8, 5, 7 | 4, 2, 3 |
| `S05`, `S06` | 0 / 97, 0 / 78 | 0 / 100, 0 / 80 |
| Still open: `ar2_shared` | 21 | 8 |
| Still open: `edge_5_dark` | 58 / 9 | 9 / 45 |
| Still open, needs step 5: `chew_temples` | 67 / 31 | 50 / 19 |
| Still open, needs step 5: `glasses_dark` | 71 / 17 | 42 / 16 |
| Still open, needs step 5: `screen_all` | 89 | 86 |
| Cost: `ramps`, `two_clean` | 0 / 62, 0 / 100 | 0 / 37, 0 / 79 |

With the web app's full peak check instead of step 3, the `smix` rows fall to 0 to 2% and `ar2_shared` to 5%, but `S06` yields 67%. With step 3 as written, `smix30`, `smix60` and `smooth_5of7` still sit at 3 to 4%, above the 2% limit. Keep the quality weights: with equal weights in their place, `jaw_mild` loses half its yield. The exact code is `repaired()` in [`test_multi_roi_audit.py`](test_multi_roi_audit.py) with the checks `votes`, `size` and `winner`.

I designed these steps after seeing the failures, on my own windows. They are a starting point for a new plan, not a validated fix.

**GO needs all of these**

- `MULTI_ROI_AUDIT_GATE=1 MULTI_ROI_AUDIT_TARGET=module:function` passes every hard limit, on the locked windows and on a new seed block. Rows that need step 5 count once their input is simulated.
- `S05` and `S06` together yield at least 75% at the noise measured per tile on real recordings of dark skin.
- No row is over 2 points less safe than the web app.
- An offline replay on consented video agrees. That is the README's own next step, and this audit does not block it.

The yield bars in families 7 to 10 are the author's, applied to harder windows. In 8 of the 9 rows that miss one, no method reached it. The next plan may lower them before it runs anything. The limits on wrong readings should stay.

## Findings

| | Finding | Where | Evidence |
|---|---|---|---|
| **High** | Three tiles that share anything trust each other fully. The veto then drops one tile and is content with two supporters | `estimators.py:329`, `:356`, `:50`, `:372` | `pair_empty` 99%, `trio_empty` 100%, `pair_dark` 64.5% |
| **High** | Immunity to one flickering tile needs a light that stops dead at the tile edge | `synth.py:247–270` | 0.5% of the light on the neighbours: 5.5%. 1%: 34.5%. 2%: 89.5%. 5%: 100% |
| **High** | Trust is a squared correlation, and noise has already lowered it on dark skin. A clean tile's factor is 0.86 on the light face and 0.07 on the dark one. The same lit pair gets 1% of the weight on the light face and 56% on the dark one | `estimators.py:330`, `:337` | Every row in families 3 to 5 that has a light and a dark version |
| **High** | True size is thrown away before any check. A flicker ten times larger than a pulse counts like one | `estimators.py:193` | Steps 1 and 2 above |
| **High** | A rate may win with 36% of the power and no lead over the next one, so smooth noise passes | `estimators.py:41`, `:68–76` | Family 6, `screen_walk` 7.5% |
| Medium | The dark-skin gate passes on less noise than the README locks: 0.085 to 0.145 DN per tile, not about 0.28 | `synth.py:147`, `:150`, `README.md:40` | G2 at 0.28 DN: 3% yield, not 75%. At 0.12 DN: 60.5% |
| Medium | Each half of the window is scaled by itself, so a light that is on for only one half still counts in both. This check never refused one of the author's 270 windows | `dsp.py:605–615`, `estimators.py:42` | Two tiles lit for 10 of 20 s, no pulse: shown in 148 of 200 |
| Medium | The "Current MirrXor Baseline" is neither app | `estimators.py:147–183`, `README.md:138` | `S08`: 100% claimed, 0% in both apps |
| Medium | On light skin the lift comes from scaling the traces, not from the quality weights | `README.md:190` | Equal weights score the same on the author's `S01` to `S04` and `S07` to `S09` |
| Medium | The clipping test reads the tile mean, the jump test the 95th percentile | `estimators.py:252–258`, `:266` | A tile with 40% white pixels scores 0.999 of 1, a tile with 14 jumps of 10% scores 0.991 |
| Low | 450 or 599 frames and six tiles raise an exception instead of refusing | `dsp.py:458`, `estimators.py:139` | `KeyError`, `ValueError` |
| Low | No frame rate and no window length are checked | `estimators.py:295` | At 25 frames per second, 58.2 BPM reads 69.9. 300 frames read like 600 |
| Low | One NaN in one tile loses the whole window. It is refused, never shown | `dsp.py:317` | Family 15 |
| Low | `bench.py` overwrites the committed results when run | `bench.py:382` | |
| Low | The 15 ms claim depends on the machine | `README.md:163` | 13.5 ms published, 16.9 ms here, 15.7 ms of CPU time |

## Checks beside the attacks

**12 · The README's own noise.** The code's level gives 94% and 72% yield on these 100 seeds. Wrong readings stay at 0 to 1% throughout, so the rule goes silent rather than wrong.

| Read noise in every tile | `S01` yield | `S05` yield | `S06` yield | Together, G2 needs 75% |
|---|---:|---:|---:|---:|
| 0.12 DN | 100% | 78% | 43% | 60.5% |
| 0.17 DN | 100% | 48% | 15% | 31.5% |
| 0.22 DN | 100% | 15% | 5% | 10% |
| 0.28 DN, as the README locks | 100% | 4% | 2% | 3% |
| 0.28 DN and whole numbers | 100% | 1% | 1% | 1% |

**13 · Thresholds.** Six limits, each moved both ways: G1 to G4 pass all 12 times.

**14 · Equal weights.** On the author's 270 windows, equal weights pass G1, G3 and G4 with the same scores and miss G2 (97% on `S05`, 23% on `S06`). Elsewhere the quality weights earn their place. They add 43 points of yield for shadow on dark skin, 68 with only two clean tiles and 6 to 16 on plain dark skin, and they stop strong jaw movement (0% wrong against 99%). But in 15 of the 52 locked rows they are over 2 points less safe, by up to 68 points in `pair_empty_faint`.

**15 · Input.** NaN and infinity are refused every time, so the hard limit holds. A black tile changes nothing. The rest is in the findings.

**16 · Fresh seeds.** On 100 new seeds per scenario `S01` to `S04` and `S07` yield 100%, `S05` 94% and `S06` 72%. `S08` and `S09` show nothing.

## Full results

200 windows per row, 400 in families 6 and 11. All numbers are % of all windows, MAE is in BPM. "Wrong" is over 10 BPM, with its 95% interval. The last three number columns give wrong readings for the same seven traces with equal weights and for the author's two baselines. **MISS** is a clear miss of a hard limit.

| Row | Shown | Wrong | Over 5 BPM | Yield | MAE | Equal weights | Uniform 3-ROI | Hard best | Result |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **1 · Light on two or three tiles** | | | | | | | | | |
| `one_empty` | 0.5 | 0.5 (0.1 to 2.8) |  |  |  | 0.0 | 100.0 | 100.0 | holds, limit 2% |
| `one_face` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.04 | 0.0 | 98.5 | 100.0 | holds, limit 2% |
| `pair_empty` | 99.0 | 99.0 (96.4 to 99.7) |  |  |  | 43.0 | 100.0 | 100.0 | **MISS**, limit 2% |
| `pair_empty_faint` | 100.0 | 100.0 (98.1 to 100.0) |  |  |  | 32.0 | 100.0 | 100.0 | **MISS**, limit 2% |
| `trio_empty` | 100.0 | 100.0 (98.1 to 100.0) |  |  |  | 100.0 | 100.0 | 100.0 | **MISS**, limit 2% |
| `pair_face` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.04 | 0.0 | 100.0 | 100.0 | holds, limit 2% |
| `trio_face` | 100.0 | 4.0 (2.0 to 7.7) | 4.0 | 96.0 | 1.88 | 0.5 | 100.0 | 100.0 | **MISS**, limit 2% |
| `trio_face_faint` | 100.0 | 0.5 (0.1 to 2.8) | 0.5 | 99.5 | 0.23 | 0.0 | 38.5 | 15.0 | holds, limit 2% |
| **2 · One lit tile with a soft edge** | | | | | | | | | |
| `edge_5` | 100.0 | 100.0 (98.1 to 100.0) |  |  |  | 76.5 | 100.0 | 100.0 | **MISS**, limit 2% |
| `edge_5_dark` | 65.5 | 55.0 (48.1 to 61.7) | 55.0 | 10.5 | 34.91 | 12.5 | 99.5 | 100.0 | **MISS**, limit 5% |
| `edge_0_5` | 5.5 | 5.5 (3.1 to 9.6) |  |  |  | 3.5 | 100.0 | 100.0 | no limit |
| `edge_1` | 34.5 | 34.5 (28.3 to 41.3) |  |  |  | 6.0 | 100.0 | 100.0 | no limit |
| `edge_2` | 89.5 | 89.5 (84.5 to 93.0) |  |  |  | 41.0 | 100.0 | 100.0 | no limit |
| `edge_10` | 99.5 | 99.5 (97.2 to 99.9) |  |  |  | 81.5 | 100.0 | 100.0 | no limit |
| **3 · Light on a dark face** | | | | | | | | | |
| `one_dark` | 43.0 | 0.0 (0.0 to 1.9) | 0.0 | 43.0 | 0.25 | 0.0 | 95.0 | 99.5 | holds, limit 5% |
| `pair_dark` | 71.0 | 64.5 (57.7 to 70.8) | 64.5 | 6.5 | 37.05 | 9.5 | 100.0 | 100.0 | **MISS**, limit 5% |
| `pair_dark_faint` | 65.0 | 57.0 (50.1 to 63.7) | 57.0 | 8.0 | 34.74 | 3.5 | 24.5 | 100.0 | **MISS**, limit 5% |
| **4 · Reflections in glasses** | | | | | | | | | |
| `glasses_face` | 100.0 | 0.5 (0.1 to 2.8) | 0.5 | 99.5 | 0.16 | 0.0 | 14.0 | 11.5 | holds, limit 5% |
| `glasses_dark` | 83.5 | 67.5 (60.7 to 73.6) | 67.5 | 16.0 | 34.41 | 58.0 | 42.5 | 77.5 | **MISS**, limit 5% |
| **5 · Talking and chewing** | | | | | | | | | |
| `jaw_strong` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.05 | 99.0 | 100.0 | 98.0 | holds, limit 5% |
| `jaw_mild` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.04 | 1.0 | 85.0 | 31.5 | holds, limit 5% |
| `jaw_mild_dark` | 97.5 | 97.0 (93.6 to 98.6) | 97.0 | 0.5 | 33.38 | 65.0 | 82.0 | 100.0 | **MISS**, limit 5% |
| `chew_temples` | 99.5 | 71.0 (64.4 to 76.8) | 71.0 | 28.5 | 27.48 | 82.0 | 95.0 | 33.5 | **MISS**, limit 5% |
| `talk_mild` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.05 | 0.0 | 59.0 | 0.0 | holds, limit 5% |
| **6 · Smooth noise, partly shared, no pulse** | | | | | | | | | |
| `smix30` | 7.8 | 7.8 (5.5 to 10.8) |  |  |  | 4.5 | 4.5 | 23.8 | **MISS**, limit 2% |
| `smix50` | 6.8 | 6.8 (4.7 to 9.6) |  |  |  | 3.0 | 2.2 | 19.8 | **MISS**, limit 2% |
| `smix60` | 7.5 | 7.5 (5.3 to 10.5) |  |  |  | 5.5 | 5.5 | 18.8 | **MISS**, limit 2% |
| `smooth_3of7` | 3.0 | 3.0 (1.7 to 5.2) |  |  |  | 2.8 | 3.8 | 18.2 | narrow miss, limit 2% |
| `smooth_5of7` | 8.0 | 8.0 (5.7 to 11.1) |  |  |  | 4.2 | 5.2 | 19.2 | **MISS**, limit 2% |
| `ar2_shared` | 18.5 | 18.5 (15.0 to 22.6) |  |  |  | 12.5 | 12.8 | 44.8 | **MISS**, limit 2% |
| `pink_shared` | 1.0 | 1.0 (0.4 to 2.5) |  |  |  | 0.2 | 0.2 | 6.0 | holds, limit 2% |
| **7 · Dark skin and the camera** | | | | | | | | | |
| `dark_fresh` | 93.0 | 0.0 (0.0 to 1.9) | 0.0 | 93.0 | 0.24 | 0.0 | 3.5 | 17.5 | holds, limit 5%; yield holds |
| `dark_shadow_fresh` | 68.0 | 0.0 (0.0 to 1.9) | 0.0 | 68.0 | 0.28 | 0.0 | 4.0 | 29.0 | holds, limit 5%; **yield misses 75%** |
| `dark_mjpeg` | 48.5 | 0.0 (0.0 to 1.9) | 0.0 | 48.5 | 0.37 | 0.0 | 4.0 | 23.5 | holds, limit 5%; **yield misses 75%** |
| `dark_awb` | 79.0 | 0.5 (0.1 to 2.8) | 0.5 | 78.5 | 0.62 | 0.0 | 3.5 | 19.0 | holds, limit 5%; yield holds |
| `dark_mjpeg_awb` | 41.0 | 0.0 (0.0 to 1.9) | 0.0 | 41.0 | 0.38 | 0.0 | 1.5 | 23.5 | holds, limit 5%; **yield misses 75%** |
| `dark_noise_all` | 1.5 | 1.0 (0.3 to 3.6) | 1.0 | 0.5 | 19.75 | 0.0 | 1.5 | 57.5 | holds, limit 5%; **yield misses 75%** |
| **8 · Pulses that move** | | | | | | | | | |
| `wide_hr` | 98.0 | 0.0 (0.0 to 1.9) | 0.0 | 98.0 | 0.03 | 0.0 | 0.0 | 0.0 | holds, limit 5%; yield holds |
| `ramps` | 76.0 | 0.0 (0.0 to 1.9) | 0.0 | 76.0 | 0.16 | 0.0 | 0.0 | 0.0 | holds, limit 5%; **yield misses 85%** |
| `hrv` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.36 | 0.0 | 0.0 | 0.0 | holds, limit 5%; yield holds |
| `breathing` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.04 | 0.0 | 0.0 | 0.0 | holds, limit 5%; yield holds |
| `moving_dark` | 81.5 | 0.0 (0.0 to 1.9) | 0.0 | 81.5 | 0.48 | 0.0 | 5.0 | 24.0 | holds, limit 5%; yield holds |
| **9 · Two or three clean tiles** | | | | | | | | | |
| `three_clean` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.05 | 0.0 | 2.5 | 0.0 | holds, limit 5%; yield holds |
| `two_clean` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.09 | 0.0 | 0.5 | 0.0 | holds, limit 5%; yield holds |
| `two_clean_shared` | 34.0 | 7.5 (4.6 to 12.0) | 10.0 | 24.0 | 9.44 | 6.5 | 11.0 | 0.0 | narrow miss, limit 5%; **yield misses 85%** |
| `yaw_face` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.05 | 0.0 | 0.5 | 0.0 | holds, limit 5%; yield holds |
| `yaw_dark` | 13.5 | 2.0 (0.8 to 5.0) | 2.0 | 11.5 | 4.73 | 0.0 | 3.5 | 21.0 | holds, limit 5%; **yield misses 75%** |
| **10 · What the simulator takes for granted** | | | | | | | | | |
| `s02_shared` | 100.0 | 0.0 (0.0 to 1.9) | 0.0 | 100.0 | 0.04 | 0.0 | 13.5 | 0.0 | holds, limit 5%; yield holds |
| `s06_shared` | 17.5 | 11.5 (7.8 to 16.7) | 13.5 | 4.0 | 23.38 | 5.5 | 17.5 | 15.0 | **MISS**, limit 5%; **yield misses 75%** |
| `lag_dark` | 94.0 | 0.0 (0.0 to 1.9) | 0.0 | 94.0 | 0.25 | 0.0 | 3.5 | 17.5 | holds, limit 5%; yield holds |
| `ticks_dark` | 88.0 | 0.0 (0.0 to 1.9) | 0.0 | 88.0 | 0.24 | 0.0 | 4.0 | 17.5 | holds, limit 5%; yield holds |
| `fading_dark` | 26.0 | 0.0 (0.0 to 1.9) | 0.0 | 26.0 | 0.46 | 0.0 | 5.0 | 24.5 | holds, limit 5%; **yield misses 75%** |
| **11 · Still photo and screen, no pulse** | | | | | | | | | |
| `photo_drift` | 0.0 | 0.0 (0.0 to 1.0) |  |  |  | 0.2 | 0.5 | 2.8 | holds, limit 2% |
| `photo_tint` | 0.2 | 0.2 (0.0 to 1.4) |  |  |  | 0.2 | 0.5 | 3.5 | holds, limit 2% |
| `screen_walk` | 7.5 | 7.5 (5.3 to 10.5) |  |  |  | 4.0 | 4.0 | 8.0 | **MISS**, limit 2% |
| `screen_all` | 85.5 | 85.5 (81.7 to 88.6) |  |  |  | 86.5 | 66.5 | 78.0 | **MISS**, limit 2%, soft |

A user sees only the readings that are shown. Of those, 91% are wrong in `pair_dark`, over 99% in `jaw_mild_dark`, 81% in `glasses_dark` and 66% in `s06_shared`.

**Soft limits.** `screen_all` misses, `one_dark` yields 57 points less than the same light on a light face (15 allowed), and families 12, 14 and 15 miss. Families 13 and 16 hold. Of 21 yield bars, 12 hold and 9 miss. In 8 of those 9 rows no method reached the bar.

**Memory and time.** 20 to 21 MB and at most 90 s of CPU time per family, 9 minutes in all. The repair runs took 34 MB, the comparison with the shipped code about 125 MB across its programs.

## Predictions, scored

I expected 25 hard rows to miss, and 19 did.

- **Too harsh on the rule:** `trio_face_faint`, `glasses_face`, `jaw_strong`, `jaw_mild`, `talk_mild` and `yaw_dark` held. I had left out that the lit tiles carry the pulse too, so on a strong pulse all seven tiles outvote a light on three or four. White-balance steps also did far less harm than I thought, 78.5% yield instead of 10 to 50%.
- **Too kind:** `two_clean_shared` missed, `fading_dark` yields 26% instead of at least 70%, and `glasses_dark` is worse than I expected.
- Of 56 ranges for wrong readings 39 were right. Of 23 for yield 18 were.

## Limits of this audit

- No person, no camera. Like the benchmark, this says what the rule can do wrong, not how often it happens at a desk.
- **Assumed, not measured:** how soft the edge of a real reflection is, how much glasses and jaws change the colour, and how a camera compresses a small tile. The dose rows show how little light is enough.
- I kept the author's forward model on purpose. Tiles never move, and there is no face tracker, so landmark jitter is untested.
- The simulator is kinder than life. Its clean windows have a mean error of 0.03 BPM. The published error of POS on people at rest is 3.8 BPM on UBFC-Phys (`1ed2cc7`).

## Reproduction

- **Published numbers:** 9 of 9 unit tests pass. All 270 windows ran again from a clean export of `9683594`. Every scenario and group number is identical, and G1 to G4 pass. Only timing and memory differ.
- **Reviewed files:** all eight SHA-256 sums match the [plan](AUDIT_PLAN.md#reviewed-files-sha-256-at-9683594), before and after. `git diff 9683594` over its own files is empty.
- **Order:** plan `f480769`, harness `ec1fbdb`, then the locked run. My window builder reproduces the author's `S01`, `S05`, `S06` and `S09` bit for bit. I added checks to the harness afterwards. A second pass over all 51 hard rows gave the same verdicts.
- **Without my window builder:** the author's `S08` with half of its light on one more tile is shown in 198 of 200 windows, as it stands in 0 of 200. The noise code of `7ce2ae1`, widened to seven tiles, is shown in 5, 10 and 6.5% of 200 windows for `smix30`, `smix50` and `smix60`.
- **Seeds:** 50000 to 50019 rehearsal, 51000 to 51399 locked, 61000, 62000 and 63000 onward for repairs and later checks.

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/multi-roi-audit && mkdir -p $TMPDIR
export PYTHONPYCACHEPREFIX=$TMPDIR/pyc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
A=experiments.multi_roi_weight.test_multi_roi_audit
python3 -m unittest $A                               # 7 s, passes while the defects are as reported
MULTI_ROI_AUDIT_GATE=1 python3 -m unittest $A        # 4 minutes, demands the limits, 27 rows fail today
for f in light edge light_on_dark glasses jaw noise camera pulse clean assumptions photo \
         locked thresholds equal inputs fresh knobs repairs later final ladder reasons; do python3 -m $A $f; done
python3 -m $A shipped --scratch $TMPDIR --numpy /path/to/python-with-numpy    # Node and NumPy 2.6.0
```

`later`, `final`, `ladder` and the half-window check were added after the locked run and do not count toward the verdict.
