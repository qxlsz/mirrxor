# Audit of the Mac POS noise fix (`04641c2`): hold

**Do not merge `04641c2` into `main` yet.** Its numbers are real. Every count in its results table came back exactly, and noise no longer shows a heart rate. But the fix gets there mostly by staying silent, and it takes green light for a pulse.

| 179 windows of 12 real people | Main | Fix |
|---|---:|---:|
| Correct readings | 46 | **6** |
| Wrong readings | 8 | **0** |
| People with at least one correct reading | 12 | **3** |

**Main** is the rule in the Mac app today (`ff7b5dc`). A reading is **wrong** if there is no pulse or if it is over 10 BPM off, and **right** within 5 BPM. The [plan](AUDIT_POS_PLAN.md) with every limit and prediction was pushed as `ab90d7f` before any reviewed code ran. By its rules, 6 rows are a new hole and 14 are silenced. One would be enough for **HOLD**.

Main is no good alternative. It shows a number in 26% of pure-noise windows. But it is the better starting point: keep its rule, which finds the right rate on real people, and add checks to it. I tried that. It closes the holes, but its main limit still has to be set on real recordings. See [From HOLD to GO](#from-hold-to-go).

## What goes wrong

1. **Real people get no reading.** 41 windows are right only on main, one only with the fix (p = 2 × 10⁻¹¹). In 43 of the 94 windows that reach the rule, the fix finds the right peak and then refuses all but 6.
2. **Dark skin is no longer wrong because nothing is shown.** The record reports `S05` as 51 and 54 wrong of 200 before, 0 after. On the same windows plus the development seeds, 600 in all, the fix shows **nothing at all**. Main has 92 right and 163 wrong, so silence is the lesser evil there, but the record has to say so. On the author's own faces the fix reads 92% of windows in skin tones I and II and 73% in V and VI. That gap of 19 points (± 4) is over our limit of 15 (`bench/README.md`, G4). Main has none.
3. **Green light is read as a pulse.** Light tilted 30% towards green and as weak as a pulse is shown in 100% of windows without a pulse, on main in 29%. Strong green light gives 19% against 0, random screen colours 14 against 1, the ripple of lamps with slow red phosphor 21 against 2. In our optical model the green light has the colour of a daylight pulse, so no colour limit can stop it. The browser also looks at the wall behind the face. That check was not ported.
4. **A changing heart rate silences it.** At 1 BPM per second it reads 14%, main 98%. At 1.5 it reads none, main 80%. With a clean signal 46% get through at 1, still none at 1.5.
5. **The limits were set on faces that are too easy.** The author's simulated pulse is almost pure green. In the colour of a daylight pulse, with the same green strength, the yield falls from 89 to 39%. On real faces the coherence of main's correct readings has a median of 0.41. The limit is 0.55, and 11 of the 46 reach it.
6. **The test for the original bug cannot fail.** Its noise leaves out the shot noise of the original recipe and is half as strong. The old rule passes that test with 0 of 200 windows shown. With the original noise it shows 26%.

**Old holes that stay open,** no worse than on main: light that spills over by 30% or more onto a second region (100 and 67% shown), weak green light on a live face (41%), a nod across redder skin (8%), phase jumps every 2 to 3 seconds (15%).

## What holds

- **Noise.** 2 of 7,400 windows of plain, smoothed and narrow noise are shown, on main 1,080. The v0.11 blind spot is closed at every mix from 30 to 90%, 0 of 2,100. The published `S09` gives 0 of 2,200. Only narrow noise as weak as a pulse still gets through, 0 to 9% against 60 to 68% on main.
- **Without a lamp it is never wrong about a pulse.** 0 of 9,400 simulated windows and 0 of 179 real ones. Main is wrong in 165 and 8.
- **On a live face under a lamp it is safer than main.** Weak green light: 41% wrong against 63. Weak magenta light: 0 against 60. Chewing: 0 against 22. The exception is strong green light, 10% against 0.3.
- **White, warm and cool lamps** are never taken for a pulse, weak or strong, alone or on a face. Neither are seven kinds of white lamp in five kinds of room light.
- **`PulseDecoder` is untouched.** Every shared function and every output is identical bit for bit on 300 windows, on Metal and CPU, with synthetic and random weights. All other `macpulse` files are byte-identical.
- **Broken input** is refused quietly, in 17 cases where main raises an exception.
- **Frame timing.** 60, 24, uneven and 16 to 20 frames per second keep 84 to 92%.
- **Tests.** The author's suites pass as reported, 240 tests in the full sandboxed Mac suite.

## Real faces

The windows come from MCD-rPPG (CC BY 4.0) and were cut for the browser model with the Mac app's three regions. A finger sensor gives the true rate. I ran them through the app's own decoder objects at both revisions as well, with the same result in all 179.

| | Windows |
|---|---:|
| Stopped by the white-balance guard before either rule, on main as well | 84 |
| Stopped by the colour-jump check | 1 |
| Reach the rule | 94 |
| … and the fix has the right peak | 43 |
| … and the fix shows it | 6 |

Where main is right and the fix is silent, the reasons are `weak_consensus` 13, `weak_peak` 13, `unstable` 12 and `competing_peak` 3. The colour check is not the main cause here, against my expectation. 34 of the 43 windows with the right peak pass it. The browser's rule reads 11 of these windows and none wrong.

## From HOLD to GO

**Build**

1. **Keep the rule on main and only add checks.** An added check can withhold a reading but never create one, so it cannot open a new hole. The fix replaced the rule instead and lost `common ≤ 0.90`, the limit that stops strong room light.
2. **Let coherence decide, and set its limit on real recordings.** Of all checks it tells main's right readings on real faces best from its wrong ones. Take one of each, and the right one has the higher coherence in 82% of cases. The other new checks mostly repeat it. Without peak share, rival ratio, both halves, two of three regions and regions in step, plain noise stays at 0.3% and the average yield of twelve simulated rows rises from 45 to 59%.
3. **Follow the drift that the two halves already show.** On its own that raises the yield at 1 BPM per second from 43 to 88%. Searching for the best-fitting drift, or using longer blocks, made things worse.
4. **Port the wall check:** the margins from `camera.js:93-113` into `stream.py`, the rule from `model_runtime.mjs:1621-1628`. With a quiet wall in view the colour limits can be wider, which brings back pulses with a visible brightness beat.
5. **Refuse a raw swing over 1%** in any channel of any region at the shown rate. That stops strong lamps, phosphor ripple and light on two regions.
6. **Repair the tests and the record,** see the Medium findings.

**What that did.** `repaired()` in [`test_pos_noise_audit.py`](test_pos_noise_audit.py) has all five steps, on fresh seeds from 309000. Wrong readings for the first eight rows, right ones for the others, in %.

| Row | Main | Fix | Repair candidate |
|---|---:|---:|---:|
| Pure noise, published strength, 1,000 windows | 26.1 | 0 | 0.1 |
| Smoothed noise, 50% shared | 50.0 | 0 | 0 |
| 1/f noise | 35.3 | 0 | 1.3 |
| Phase jumps, 1,000 windows | 45.5 | 1.3 | 2.7 |
| Weak green light, wall in view | 30.7 | 99.7 | 0 |
| Strong green light, wall in view | 0 | 25.7 | 0 |
| Phosphor ripple, wall in view | 1.0 | 22.3 | 0 |
| Weak green light on a live face, wall in view | 64.0 | 43.3 | 0 |
| Pulse in daylight colour | 86.5 | 37.0 | 68.0 |
| Dark skin, warm light | 83.5 | 27.0 | 63.0 |
| Dark skin, half the pulse | 78.5 | 16.5 | 49.5 |
| Rate changing by 1 BPM per second | 98.0 | 8.5 | 92.5 |
| One region covered | 90.5 | 34.0 | 62.5 |
| Breathing face, tone I | 39.0 | 91.0 | 39.0 |
| **Real faces, 179 windows** | **25.7** | **3.4** | **6.7** |

**It is not a fix yet.** The last row says why: 12 right and none wrong, and I had set its limits on simulated windows. An earlier candidate, the reviewed rule with fewer checks, got 13. The row above it is the price of building on main, which refuses faces that brighten and darken with the breath. Three things stay open: a green screen that does not light the wall (16% shown without a pulse), weak light on two regions of a live face (15% wrong, 3% with the fix), and narrow noise as weak as a pulse (1 to 15%).

**The open decision is the coherence limit.** This is the candidate without its rival check. The noise columns are simulated, 550 windows each.

| Limit | Real faces, right of 46 | Real faces, wrong of 8 | Pure noise | Smoothed noise | Phase jumps | Daylight pulse |
|---:|---:|---:|---:|---:|---:|---:|
| 0.50 | 12 | 0 | 0.2% | 0.7% | 2% | 66% |
| 0.45 | 17 | 1 | 0.2% | 2% | 5% | 71% |
| 0.40 | 22 | 1 | 0.4% | 4% | 10% | 76% |
| 0.35 | 26 | 1 | 0.5% | 7% | 13% | 79% |
| 0.30 | 28 | 3 | 1.5% | 11% | 17% | 81% |

GO by the plan needs at least half of main's correct readings, 23, which lies between 0.35 and 0.40. Do not take the number from here: it is fitted to these 12 people.

**GO needs all of these**

- `MAC_POS_AUDIT_GATE=1 MAC_POS_AUDIT_TARGET=module:function` passes, real faces included. Today the fix fails 17 of its checks, main 52 and the candidate two: real faces, and the author's noise recipe.
- The limit is chosen on people set aside for fitting and scored on people nobody has used.
- The record gives the yield beside every count of wrong readings, for each skin tone.
- `main` has moved to `0d17bbd`. The reviewed code is unchanged there, but a merge now conflicts in `docs/mac-camera-preflight.md`.

## Findings

| | Finding | Where | Evidence |
|---|---|---|---|
| **High** | The limits refuse most real pulses. Three of them repeat each other: both halves, two of three regions, coherence | `features.py:379`, `:388-396`, `:403-409`, `:456` | Real faces 6 against 46, 14 silenced rows |
| **High** | Dark skin is silent, and the record shows only "0 wrong" | `docs/mac-camera-preflight.md:2085` | `S05`: 0 of 600 shown |
| **High** | The colour check opens for light tilted 23% or more towards green, and nothing looks at the wall | `features.py:330`, `:430-432` | Six rows with a new hole |
| Medium | Coherence at one fixed rate and halves within 6 BPM refuse a changing heart rate | `features.py:393-394`, `:448` | Ramps 14 and 0% |
| Medium | `pair_empty` and `trio_empty` are listed as defects in the lock and missing from the results. The fix does not help: 158 of 600 stay 158, and 231 become 299 | `docs/mac-camera-preflight.md:1960`, `:2070-2085` | Seeds 51000, 201000 and 202000 onward |
| Medium | The test for the leak passes on the rule it should catch | `test_pos_noise_guard.py:77-88`, `:283-295` | Old rule: 0 of its 200 windows |
| Medium | 8 of the 15 checks can be deleted one at a time and no test of the author fails: 4% swing, peak share, rival ratio, both halves, two of three regions, and each of the three colour limits. Four of them change nothing in my rows either | `test_pos_noise_guard.py` | Family 22 |
| Medium | "Yield from 70 to 88%" comes from `S01`, where main reads nothing. On the author's faces of all skin tones it falls from 84 to 80% | `docs/mac-camera-preflight.md:2084` | Published counts, both blocks |
| Medium | It is not at parity with the browser. Three limits are looser, the white-balance guard is another one, and the wall check is missing. 13 to 21% of windows with a clear simulated pulse are decided differently, nearly all shown only by the Mac. On real faces the browser shows more | `features.py:331`, `:350`, `:379-404` | Family 20 |
| Low | Phase jumps pass in 1.6% of 1,000 windows. The published 5 of 200 are hidden in a pooled 0.24% | `docs/mac-camera-preflight.md:2076`, `:2078` | Family 7 |
| Low | The locked control `illum_shared_band` is missing from the results. It holds, 0 of 300 | `docs/mac-camera-preflight.md:2038` | Family 6 |
| Low | A refusal for colour is called `stale_chroma`, which meant frozen colour. A user under a green lamp reads "stale chroma" on the Session card | `features.py:434`, `charts.py:37` | |
| Low | Complex numbers are read, with a warning. An integer of 400 digits raises `OverflowError`. No caller can send either | `features.py:339-341` | Family 18 |
| Low | The evaluation script is not in the repository. Two published rows come back only with seed offsets of 300 and 600, which I had to search for | | |

**Outside this review**

- The white-balance guard stops 47% of the real windows, on main as well. It deserves its own check.
- The browser's estimator reads weak green light in 98 of 100 windows and light on two regions in 100 of 100 when it gets no wall trace.

## Checks beside the attacks

**Published numbers.** Before and after, seeds 201000 and 202000 onward: `S09` 261 and 267 of 1,000, then 0 and 0. `S05` wrong 51 and 54, then 0 and 0. `S01` 0, then 200 and 200. All other rows of the results table match in both blocks as well, noise, lamps, decoys, controls, fixtures and clean faces.

**23 · A second simulator, added at the end.** It shares nothing with the author's recipes: one light and one dark skin colour, white noise, slow drift, a pulse of 0.25% in daylight colour. 200 windows per row. It does not count for the verdict, and the candidate was not tuned on it.

| | Main | Fix | Repair candidate |
|---|---:|---:|---:|
| Noise, shown | 47.5 | 0 | 0 |
| White light, no pulse, shown | 21.5 | 0 | 0 |
| Green light, no pulse, shown | 51.0 | **100** | 0 |
| Clear pulse, right | 95.5 | 100 | 95.5 |
| Twice the noise, right | 99.5 | **41.5** | 96.0 |
| The same with a pulse of 0.15%, right | 79.0 | **0.5** | 29.0 |
| Dark skin, right | 99.0 | **48.5** | 96.5 |
| Dark skin, 1.7 times the noise, right | 54.0 | **1.0** | 23.0 |
| Rate changing by 1 BPM per second, right | 96.0 | **46.0** | 96.0 |
| The same with twice the noise, right | 97.5 | **4.5** | 92.0 |
| Rate changing by 1.5 BPM per second, right | 90.5 | **0** | 90.0 |

So the fix reads strong, clean pulses every time and loses the weaker ones that main still reads. Real faces look like the weak rows.

**20 · Browser.** The author's clean faces: 89 right on the Mac, 78 in the browser. Daylight colour: 42 and 22. The 13 controls of the browser suite: 3 of 1,300 shown by both. Its two rows with strong drift: 90 and 100 on the Mac, 1 and 8 in the browser, because of its other white-balance guard.

**21 · Sessions.** Two minutes, one reading a second, 20 sessions each. The app keeps a number on screen for up to 20 seconds.

| | Fix, sessions with a false number | Fix, time on screen | Main, sessions | Main, time |
|---|---:|---:|---:|---:|
| Noise | 0 | 0% | 20 | 76% |
| Phase jumps | 6 | 7% | 13 | 65% |
| Weak narrow noise | 9 | 7% | 20 | 98% |
| Weak green light | **20** | **100%** | 8 | 40% |

**Time.** 2.7 ms of CPU per window, main 4.3. The published 2.2 ms fits a less busy machine.

## Where my predictions were wrong

I had predicted HOLD with 95%. Of 60 ranges for wrong readings 48 were right for the fix and 37 for main. Of 36 ranges for the yield 24 and 29.

- **Two lit regions are no new hole.** I expected main to refuse them. It shows them just as often.
- **The white-balance guard** stops most strong flicker and most narrow noise. I had expected nearly every strong green lamp to pass, and it is 19%.
- **The colour check** costs little on real faces. I had blamed it first.
- **Narrow noise** holds far better than I thought, 0.3% where I expected up to 20%.
- **Main** is worse than I thought under lamps on a live face, and better on pulses as measured in one study of real faces.

## Slips and changes to the plan

- **A sign error in my cool-LED spectrum** got past the rehearsal. It gave 2.3% false readings for white lamps. I found it because the colour contradicted my own earlier arithmetic, fixed it and reran the three rows it touched on the same seeds. White lamps are at 0. The other rows did not change.
- I added five noise rows after the rehearsal, marked "added", and the second simulator at the very end. Neither counts for the verdict.
- The plan says 20 pairs of white lamps, there are 30. The gate leaves out shuffled blocks of 1 and 2 seconds, which no rule I tried refuses.
- The plan lists complex numbers under broken input, so by its letter H3 is met. I do not rest the verdict on it.
- One of my 14 silenced rows means nothing: with one dark, noisy region main reads 1.5% and the fix 0.
- Node once took 423 MB, over my limit of 180. The rerun with 87 MB gave the same answers.
- I looked at the real faces three times after the locked run, for two candidates and for the table of limits. The second candidate was designed after the first had failed there. These 12 people are used up for choosing limits.

## Limits of this audit

- **The real faces are few.** 12 people, one dataset, one webcam. No skin tone is recorded, so everything about dark skin is simulated. The windows were kept only if the finger signal was clean.
- **No lamp or screen was filmed.** The strengths of light, chewing and noise are assumptions. They show that a hole can be reached, not how often this happens at a desk.
- Most rows use the author's own simulator. A second one gives the same picture, but both are kinder than a camera. The real faces show that.
- One AI agent wrote the fix and another audited it. No human has reviewed either.

## Full results

**New hole** is rule H4 of the plan, **silenced** H5, old hole C1 and lost yield C2. Shares of all windows in %. In the first table the numbers are wrong readings, and right ones after the slash where there is a pulse. 300 windows per row, 1,000 for `s09`, `s09_published` and `jumps_author`.

| Row | Fix | Main | Result |
|---|---:|---:|---|
| **1 · Lamp, no pulse** | | | |
| `white_strong` | 0.0 | 0.0 | holds |
| `white_weak` | 0.0 | 8.3 | holds |
| `warm_strong` | 0.0 | 0.0 | holds |
| `warm_weak` | 0.0 | 8.7 | holds |
| `cool_strong` | 0.0 | 0.0 | holds |
| `cool_weak` | 0.0 | 39.0 | holds |
| `magenta_strong` | 0.0 | 0.0 | holds |
| `magenta_weak` | 0.0 | 9.7 | holds |
| `green_strong` | 19.0 | 0.0 | **new hole** |
| `green_weak` | 100.0 | 29.0 | **new hole** |
| **2 · Lamp on a live face** | | | |
| `white_strong_face` | 0.0 / 28.0 | 0.0 / 4.0 | holds |
| `white_weak_face` | 0.0 / 87.3 | 0.0 / 97.7 | holds |
| `warm_strong_face` | 0.0 / 22.7 | 0.0 / 0.0 | holds |
| `warm_weak_face` | 0.0 / 86.0 | 0.7 / 87.0 | holds |
| `cool_strong_face` | 0.0 / 20.3 | 0.3 / 2.7 | holds |
| `cool_weak_face` | 0.0 / 84.7 | 0.7 / 95.3 | holds |
| `magenta_strong_face` | 0.0 / 0.0 | 0.0 / 0.0 | holds |
| `magenta_weak_face` | 0.0 / 16.7 | 59.7 / 26.7 | holds |
| `green_strong_face` | 9.7 / 0.0 | 0.3 / 0.0 | **new hole** |
| `green_weak_face` | 41.3 / 18.3 | 63.0 / 30.0 | old hole |
| **3 · Real light sources** | | | |
| `room_lamps` | 0.0 | 0.0 | holds |
| `screen_green` | 100.0 | 45.3 | **new hole** |
| `screen_green_face` | 48.7 / 10.3 | 76.7 / 20.3 | old hole |
| `screen_random` | 13.7 | 1.3 | **new hole** |
| `ksf_ripple` | 21.0 | 1.7 | **new hole** |
| **4 · Smoothed noise, partly shared** | | | |
| `smix30` | 0.0 | 43.0 | holds |
| `smix40` | 0.0 | 42.7 | holds |
| `smix50` | 0.0 | 42.0 | holds |
| `smix60` | 0.0 | 43.3 | holds |
| `smix70` | 0.0 | 0.3 | holds |
| `smix80` | 0.0 | 0.0 | holds |
| `smix90` | 0.0 | 0.0 | holds |
| **5 · Narrow noise** | | | |
| `narrow_author` | 0.0 | 6.3 | holds |
| `narrow_97` | 0.0 | 5.0 | holds |
| `narrow_98` | 0.3 | 4.0 | holds |
| `narrow_99` | 0.3 | 5.3 | holds |
| `narrow_author_weak` (added) | 0.0 | 60.0 | holds |
| `narrow_97_weak` (added) | 0.7 | 65.0 | holds |
| `narrow_98_weak` (added) | 3.0 | 67.0 | old hole |
| `narrow_99_weak` (added) | 9.0 | 67.7 | old hole |
| **6 · Plain noise** | | | |
| `s09` | 0.0 | 0.0 | holds |
| `s09_published` (added) | 0.0 | 26.1 | holds |
| `s09_quiet` | 0.0 | 0.0 | holds |
| `s09_loud` | 0.0 | 43.3 | holds |
| `s09_still` | 0.0 | 0.0 | holds |
| `s09_sway` | 0.0 | 0.0 | holds |
| `s09_whole` | 0.0 | 0.0 | holds |
| `one_over_f` | 0.0 | 37.3 | holds |
| `illum_shared_band` | 0.0 | 0.3 | holds |
| **7 · Phase jumps** | | | |
| `jumps_author` | 1.6 | 44.2 | holds |
| `jumps_2_to_3_s` | 15.0 | 42.0 | old hole |
| **8 · Shuffled faces** | | | |
| `shuffled_frames` | 0.0 | 49.3 | holds |
| `shuffled_blocks_0_5s` | 0.3 | 65.3 | holds |
| `shuffled_blocks_1s` | 6.0 | 78.0 | old hole |
| `shuffled_blocks_2s` | 13.3 | 84.0 | old hole |
| `shuffled_blocks_3s` | 19.7 | 90.0 | no limit |
| `shuffled_blocks_5s` | 48.3 | 94.0 | no limit |
| `shuffled_blocks_10s` | 78.3 | 97.0 | no limit |
| **16 · Two lit regions** | | | |
| `edge_20` | 0.0 | 100.0 | holds |
| `edge_30` | 100.0 | 100.0 | old hole |
| `edge_50` | 67.0 | 67.0 | old hole |
| `edge_100` | 0.0 | 0.0 | holds |
| `pair_face` | 4.3 / 38.0 | 27.3 / 71.7 | old hole |
| **17 · Mouth and head** | | | |
| `chew_empty` | 0.0 | 51.3 | holds |
| `chew_face` | 0.0 / 4.0 | 22.3 / 15.3 | holds |
| `nod` | 7.7 | 9.0 | old hole |

| Row | Fix, right | Main, right | Main, wrong | Result |
|---|---:|---:|---:|---|
| **9 · Pulse colour by light** | | | | |
| `pulse_daylight` | 39.0 | 89.5 | 1.5 | **silenced** |
| `pulse_tungsten` | 52.0 | 95.0 | 0.0 | lost yield |
| `pulse_led4500` | 48.0 | 93.5 | 0.5 | lost yield |
| `pulse_macbook` | 69.0 | 97.0 | 0.0 | lost yield |
| `pulse_oled` | 51.0 | 93.5 | 0.5 | lost yield |
| `pulse_nightshift` | 72.0 | 97.0 | 0.0 | lost yield |
| `pulse_darkmode` | 16.0 | 74.0 | 5.0 | **silenced** |
| `pulse_halogen` | 49.0 | 93.5 | 0.5 | lost yield |
| `pulse_cool_led` | 2.5 | 57.0 | 9.0 | lost yield |
| `pulse_author` | 89.0 | 98.5 | 0.0 | holds |
| **10 · Pulses as on real faces** | | | | |
| `real_rest` | 6.0 | 60.0 | 6.5 | lost yield |
| `real_speaking` | 0.5 | 42.5 | 13.5 | lost yield |
| `real_india` | 0.5 | 43.0 | 12.5 | lost yield |
| `real_sierra_leone` | 1.0 | 32.0 | 18.0 | lost yield |
| `brightness_20` | 26.5 | 89.5 | 1.5 | **silenced** |
| `brightness_40` | 7.0 | 89.5 | 1.5 | **silenced** |
| `brightness_80` | 0.0 | 88.0 | 1.5 | **silenced** |
| **11 · Dark skin** | | | | |
| `tone1_still` | 96.0 | 96.0 | 0.0 | holds |
| `tone1_breathing` | 96.0 | 43.0 | 0.0 | holds |
| `tone1_restless` | 87.0 | 95.0 | 0.0 | holds |
| `tone2_still` | 94.0 | 96.0 | 0.0 | holds |
| `tone2_breathing` | 95.0 | 49.0 | 0.0 | holds |
| `tone2_restless` | 85.0 | 95.0 | 0.0 | holds |
| `tone3_still` | 94.0 | 99.0 | 0.0 | holds |
| `tone3_breathing` | 93.0 | 56.0 | 0.0 | holds |
| `tone3_restless` | 80.0 | 97.0 | 0.0 | lost yield |
| `tone4_still` | 86.0 | 96.0 | 0.0 | holds |
| `tone4_breathing` | 82.0 | 63.0 | 0.0 | holds |
| `tone4_restless` | 66.0 | 93.0 | 0.0 | lost yield |
| `tone5_still` | 93.0 | 96.0 | 0.0 | holds |
| `tone5_breathing` | 86.0 | 50.0 | 0.0 | holds |
| `tone5_restless` | 74.0 | 93.0 | 0.0 | lost yield |
| `tone6_still` | 72.0 | 95.0 | 0.0 | lost yield |
| `tone6_breathing` | 67.0 | 57.0 | 0.0 | holds |
| `tone6_restless` | 46.0 | 90.0 | 0.0 | lost yield |
| `dark_even_noise` | 33.5 | 83.0 | 1.5 | **silenced** |
| `dark_half_pulse` | 18.5 | 77.5 | 4.5 | **silenced** |
| `dark_warm_room` | 26.0 | 87.5 | 1.0 | **silenced** |
| **12 · Moving rate** | | | | |
| `ramp_0_5` | 87.5 | 98.0 | 0.0 | lost yield |
| `ramp_1_0` | 14.0 | 97.5 | 0.0 | **silenced** |
| `ramp_1_5` | 0.0 | 79.5 | 0.0 | **silenced** |
| `breath_swing` | 86.5 | 99.0 | 0.0 | lost yield |
| `slow_swing` | 67.0 | 97.0 | 0.0 | lost yield |
| **13 · Slow and fast hearts** | | | | |
| `hearts_45_52` | 0.0 | 0.0 | 0.7 | holds |
| `hearts_168_185` | 0.0 | 0.0 | 0.7 | holds |
| `hearts_56_62` | 90.0 | 95.5 | 0.0 | holds |
| `hearts_135_165` | 81.5 | 98.5 | 0.0 | lost yield |
| **14 · Frame timing** | | | | |
| `fps_60` | 89.5 | 98.0 | 0.0 | holds |
| `fps_24` | 86.5 | 98.0 | 0.0 | lost yield |
| `fps_uneven` | 92.0 | 98.0 | 0.0 | holds |
| `fps_16_20` | 83.5 | 98.0 | 0.0 | lost yield |
| **15 · One region** | | | | |
| `one_covered` | 35.0 | 89.0 | 0.5 | **silenced** |
| `one_dark_noisy` | 0.0 | 1.5 | 0.0 | **silenced** |
| `one_moving` | 13.0 | 17.0 | 0.0 | holds |
| `one_chewing` | 10.5 | 14.0 | 1.0 | holds |
| **19 · Real faces** | | | | |
| `faces` | 3.4 | 25.7 | 4.5 | **silenced** |
| `faces_white` | 3.4 | 27.4 | 4.5 | **silenced** |

In the second table the fix has no wrong reading in any row. 200 windows per row, 100 for the skin tones, 300 for the two rows outside the range, 179 for real faces. Real faces under weak green light: 34% wrong, main 42%.

## Reproduction

- Order: plan `ab90d7f`, harness `b344503`, then the locked run on seeds 301000 onward. A last run of all 31,837 windows from the final file gave the same result in every window, apart from the three rows of the slip.
- My rebuilt recipes equal the author's bit for bit when nothing is changed. My copy of main's rule and the app's own `POSDecoder` at both revisions agree in rate and status on 719 windows.
- The four reviewed files have the SHA-256 sums of the [plan](AUDIT_POS_PLAN.md#reviewed-files-sha-256-at-04641c2), before and after.
- Python 3.13.18 with the pins of `mac_app/requirements.txt`, one process and one thread, 57 MB per family, 104 MB for the tests.

```sh
export XDG_CACHE_HOME=...                                                  # only for the real faces
python -m unittest macpulse.test_pos_noise_audit                           # 10 tests, 35 s, pass while the results are as reported
MAC_POS_AUDIT_GATE=1 python -m unittest macpulse.test_pos_noise_audit      # demands the limits, 17 failures on 04641c2
MAC_POS_AUDIT_GATE=1 MAC_POS_AUDIT_TARGET=macpulse.test_pos_noise_audit:repaired python -m unittest macpulse.test_pos_noise_audit
python -m macpulse.test_pos_noise_audit 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 19 23 # every row at full size, 5 minutes
python -m macpulse.test_pos_noise_audit 18                                 # broken input, 21 sessions, 22 the author's tests
python -m macpulse.test_pos_noise_audit 20 --scratch <empty folder>        # prints the Node command, then run it again
```
