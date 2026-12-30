# Audit of the seam-fixed composite preflight (`49eaf43`): hold

**Do not let `v2_seam_fixed` decide which heart rates people see.** Its published numbers are real, every one came back. But 28 of the 51 attacks in the locked [plan](AUDIT_PLAN.md) clearly miss their hard limit, and 23 hold. One clear miss is enough for **HOLD**. The plan explains every row name.

| Use | Verdict | Why |
|---|---|---|
| **A.** The composite decides and shows the number | **HOLD** | 28 clear misses |
| **B.** Its Stages 1 and 2 only refuse, in front of the web app's estimator | **CONDITIONAL-GO** | Not as they are: they raise an exception on uneven nodding and refuse every dark face in the dimmest warm light. The [repaired](#from-hold-to-go) Stage 2 alone took the web app from 564 wrong readings to 0 in 5,100 fresh windows |
| Offline replay on consented video | Not blocked | It shows no number to anyone |

A reading is **wrong** here when it is shown and over 10 BPM off. Without a pulse in the window, every reading shown is wrong. **Yield** is the share of all windows that show a reading within 5 BPM. Light and dark skin mean FST I–II and V–VI.

1. **Light on the forehead wins as soon as someone talks.** Stage 2 then reads three forehead tiles and ignores the cheeks. A reflection on two of the three is shown as the heart rate in 100% of windows, on light and on dark skin. Stage 3 alone, with the cheeks, gets 4.5% wrong on light and 23.5% on dark skin.
2. **The second seam fix opened a door that `v1` kept shut.** A lamp on one cheek tile that spills 5% onto its neighbours, without a pulse: 0% shown in `v1`, 78.5% in `v2`. With 1% spill it is 0% and 56.5%, and with light on forehead and cheek of one side 0% and 100%.
3. **Dark skin pays for small disturbances.** A nod of 1.1°, a white screen in a warm-lit room and a reflection on the whole forehead give 0% wrong readings on light skin. On dark skin they give 100, 100 and 87%. The published gap of 0.00 points was measured on windows without a disturbance.
4. **When the landmarks fail, the jaw guard switches itself off.** One missing value, or landmarks that stop moving, and the author's own chewing windows are read wrongly in 92%.
5. **Today's web app is safer on these windows.** It is wrong in 553 of 5,100, the composite in 2,053. In no row is the composite over 2 points safer. It does read more, for example people who talk, where the web app stays silent.

**Swapping Stage 3 for multi-ROI v2.1 closes 22 of the 28 misses, but only if it gets all seven tiles.** With the three tiles that the composite reads while someone talks, it refuses, and everyone who talks falls silent. The other six misses are about movement and landmarks. They need repairs in Stage 2. With both, no row was over its limit on fresh windows.

## The ten questions of the task

| | Question | Answer |
|---|---|---|
| 1 | Does a reflection on two tiles get through when the wall sees none of it? | **Yes** on the forehead and on one side of the face, 100% each. **No** on both upper cheeks or one whole cheek, 0% |
| 2 | Did the one-tile deferral of Seam 2 create a new bypass? | **Yes**, see point 2 above |
| 3 | Is dark skin worse off under the same light? | **Yes** when the whole forehead is lit, 87% against 0%. **No** when only two tiles are, 0% on both |
| 4 | Does movement just below the limits get through? | **Yes.** Chewing at 45% of the author's size is wrong in 91.5% on both skins. At 25% it is 0% on light and 91% on dark skin. Uneven murmuring does no harm |
| 5 | Can a white-balance step slip in while someone talks? | **Yes, but harmlessly.** A 2 s ramp is shown in 71.5%, half a step in 100%. None of the 800 windows in this family was read wrongly |
| 6 | Did the blue-free CG5 reopen warm light? | **Not by itself.** One-sided light that it now lets in is wrong in 1.5% and yields 87%. The danger is the G−R trace that is added in warm light. It brings back white screen light that POS cancels: on dark skin 100% wrong with it, 45% without |
| 7 | Does partly shared smooth noise pass? | **Yes**, 5.5 to 7.8%. Stages 1 and 2 stop none of it |
| 8 | Does a phase offset between wall and forehead hide flicker? | **No**, 0 wrong in 600 windows |
| 9 | Is a rising pulse refused too often while talking? | **No**, 100% yield on both skins |
| 10 | What happens with damaged input? | Missing colours are refused. Missing, frozen or badly timed landmarks are not, 92 to 100% wrong. Missing wall values switch the flicker rules off, 27.5% wrong |

## What Stages 1 and 2 add to Stage 3

Stage 3 alone misses its limit in 34 of the 51 rows. Stages 1 and 2 rescue 8 of these and fail on 26. They make 4 rows worse.

- **Rescued:** all three flicker rows, light on both upper cheeks, on one whole cheek, on one forehead tile while talking, and two screens that the wall sees. The switch to the forehead is what saves the upper cheeks, from 100% to 0%.
- **Made worse:** the three rows with light on the forehead while talking, and the white screen on dark skin.
- **The seam fixes against `v1`:** Seam 2 regains 87 to 99.5% yield on two rows with a pulse and loses three rows without one. Seam 1 lets expressive talkers through, which is a real gain. But the 24 "leaks" that it closed in `T01` were all correct readings, off by 0.3 BPM on average.

## From HOLD to GO

Multi-ROI v2.1 (`5f53f5c`, here **ROI v2.1**) was pushed after my locked run. I put it in place of Stage 3, with the wall and the jaw as its optional inputs, on 100 fresh windows per row, seeds 93000 to 93099. I did not audit it by itself. Wrong readings in %, then yield.

| Row | As reviewed | ROI v2.1, three tiles while talking | ROI v2.1, always seven tiles | The same, Stage 2 repaired |
|---|---:|---:|---:|---:|
| **ROI v2.1 closes these 22** | | | | |
| `pair_forehead_empty`, `pair_side_empty`, `edge_forehead_5`, `shine_empty`, `screen_empty` | 100 | 0 | **0** | 0 |
| `edge_cheek_5`, `edge_cheek_1` | 80, 52 | 0 | **0** | 0 |
| All five `smix` rows | 3 to 11 | 0 | **0** | 0 |
| `talk_pair_empty` | 100 | 0 | **1** | 1 |
| `talk_pair_light`, `talk_pair_dark` | 100 / 0 | 0 / 0 | **0 / 21, 0 / 1** | 0 / 21, 0 / 1 |
| `shine_dark` | 86 / 14 | 0 / 100 | **0 / 100** | 0 / 100 |
| `screen_light`, `screen_dark` | 100 / 0 | 0 / 0 | **0 / 0** | 0 / 0 |
| `warm_screen_dark` | 100 / 0 | 0 / 26 | **0 / 26** | 0 / 26 |
| `chew_light`, `chew_dark` | 93 / 0 | 0 / 1, 0 / 0 | **0 / 1, 0 / 0** | 0 / 0 |
| `flicker_nan` | 24 / 76 | 1 / 51 | **1 / 51** | 0 / 0 |
| **Stage 2 has to close these 6** | | | | |
| `nod_dark` | 100 / 0 | 61 / 0 | 61 / 0 | **0 / 0** |
| `chew_nan`, `chew_frozen` | 95 / 0 | 95 / 0 | 95 / 0 | **0 / 0** |
| `slow_cadence`, `chew_25fps` | 100 / 0 | 0 / 0 | 100 / 0 | **0 / 0** |
| `nod_irregular` | 34 exceptions | 34 exceptions | 34 exceptions | **none, 0 / 7** |
| **Readings that should stay** | | | | |
| `C01` to `C03`, `R01`, `S01`, `T03` to `T05` | 0 / 100 | 0 / 98 to 100 | 0 / 98 to 100 | 0 / 98 to 100 |
| Talking: `R02`, `T02` | 0 / 100 | **0 / 0** | 0 / 100, 0 / 98 | 0 / 99, 0 / 95 |
| `rise_talk_light`, `rise_talk_dark` | 0 / 100 | **0 / 0** | 0 / 98, 0 / 70 | 0 / 97, 0 / 69 |
| **All 5,100 windows of the hard rows** | | | | |
| Wrong, right | 2,059, 1,581 | 252, 942 | 453, 1,528 | **1, 1,468** |

What stays unequal is the yield. With a white screen in warm light ROI v2.1 reads 100% of light and 26% of dark faces, with a rising rate while talking 97 and 69%. On the locked windows the last column holds all 51 hard limits as well. It misses two yields, both on dark skin: `rise_talk_dark` reaches 65.5% instead of 75%, and `T03` at the locked light 86% instead of 95%.

**1 · Swap Stage 3 for ROI v2.1 and give it all seven tiles, the wall and the jaw.** Drop the switch to three tiles at `pipeline.py:1643`, since ROI v2.1 lowers the cheeks by itself when the jaw moves. Its jaw input has the same hole as the composite: one missing value switches it off without a word (`estimators_v2.py:629`).

**2 · Repair Stage 2**

- `pipeline.py:822` and `:825`: drop the 0.70° shortcut. It empties a spectrum that `:916` and `:919` then read.
- `:804`: put the landmarks on the clock of the colours. Bridge short gaps, refuse when over 15% are missing, when a trace never changes or when frames stay away for over 0.55 s.
- `:901` to `:920`: compare jaw, mouth and head with the reading at any size above tracker noise. I used 0.002 for jaw and mouth and 0.15° for the head, and refused when 16% of the movement lies within 4 per minute of the reading or its double, or within 3 of its half. `dsp.py:1455` has to allow half rates below 42.

**3 · Stage 1 can wait.** I also tried a wall check without a brightness floor, the white-balance limits that ship and a stricter deferral. With ROI v2.1 no row needs them, and they silence `edge_t05` and `step_calm`.

**4 · Repair the benchmark.** Light on the forehead and on one side, lights the wall hardly sees, movement at 25 to 65% of full size, landmarks that fail, and every disturbance on light and dark skin. For each rule at least one window that only this rule stops. The light levels that the plans lock. One head pose per window.

I designed the Stage 2 repairs after seeing the failures, on my own windows. They are a starting point for a new plan, not a validated fix. The code is `repaired()` in [`test_fusion_audit.py`](test_fusion_audit.py). Before ROI v2.1 arrived I also tried the older candidate of `be95f65` as Stage 3. It closes 16 rows and leaves two noise rows at 3 and 6%.

**GO for use A needs all of these**

- `FUSION_AUDIT_GATE=1 FUSION_AUDIT_TARGET=module:function` passes on the locked windows and on a new seed block.
- No row is over 2 points less safe than the web app.
- The offline replay on consented video agrees, with light and dark skin reported apart.

## What ships today

100 windows per hard row. The web app's estimator is `ModelRuntime().estimate` at `462a672`, unchanged, with the wall's green as its background trace.

| | Composite | Web app | Web app behind Stages 1 and 2 | Both stages repaired | Repaired Stage 2 alone |
|---|---:|---:|---:|---:|---:|
| Wrong, locked windows, of 5,100 | 2,053 | 553 | 351 | | |
| Wrong, fresh windows, of 5,100 | 2,059 | 564 | 360 | 0 | **0** |
| Right, fresh windows, of 5,100 | 1,581 | 525 | 432 | 380 | 441 |
| Clean windows `C01` to `C03`, `R01`, yield | 100% | 100% | 99 to 100% | 100% | 100% |
| Talking, `R02`, yield | 100% | 0% | 0% | 0% | 0% |
| Dark face at the locked warm light, `C02` and `T03`, yield | 99%, 91% | 100%, 92% | 77%, **0%** | 99%, 85% | 100%, 92% |
| Exceptions on `nod_irregular` | 34% | none | 34% | none | none |

- **Nearly all of the web app's wrong readings come from jaw and head movement,** 551 of 553 and then 564 of 564. A repaired Stage 2 catches them without Stages 1 and 3. That is the part worth taking first.
- As they are, Stages 1 and 2 remove only a third of the wrong readings.
- The price is silence for most people who nod unevenly, 18 instead of 100% yield. This row has no shading at all, so the web app reads all of them correctly here. Real nodding shades.
- **Conditions for use B:** the repaired Stage 2 gets its own plan, passes the movement and damage families of the gate on new seeds, and proves itself in the replay on consented video.

## Findings

| | Finding | Where | Evidence |
|---|---|---|---|
| **High** | While talking, three forehead tiles decide alone, and the white-balance check looks at the same three. Two lit tiles are a majority | `pipeline.py:1643`, `:1544`, `:1079` | `talk_pair_light` 100%, Stage 3 alone 4.5% |
| **High** | The deferral counts cheek tiles only. It misses a lit forehead tile and spill onto neighbours | `pipeline.py:534–546`, `:1563` | `pair_side_empty` 100%, `edge_cheek_5` 78.5%, `v1` 0% |
| **High** | Light that hardly reaches the wall is invisible. CG4 needs a 0.28% colour swing there, and the flicker rules look at colour only after brightness has moved | `pipeline.py:405`, `:682` | `screen_light` 100%. Wrong up to a wall share of 15%, safe from 20% |
| **High** | Rhythm is compared with the reading only above a fixed size, and not at half rates below 42 | `pipeline.py:892–920`, `dsp.py:1455` | `chew_dark` 91.5%, `nod_dark` 100%, `slow_cadence` 100% |
| **High** | Landmarks are not checked for missing values, for standing still or for their clock. The jaw prototype refused missing values | `pipeline.py:804` | `chew_nan` 92%, `chew_frozen` 92%, `chew_25fps` 100% |
| **High** | Nodding without turning the head raises `KeyError` | `pipeline.py:822`, `:825`, `:918`, `dsp.py:1376`, `:1468` | 60 of 200 windows |
| **High** | In warm light the G−R trace counts as much as POS, although it does not cancel white light | `pipeline.py:1199`, `dsp.py:776` | `warm_screen_dark` 100%, without the trace 45%, test `added_trace` |
| **High** | The weaknesses of multi-ROI v1 are inherited: two supporters are enough, no clear winner is needed, true size is ignored | `pipeline.py:1079`, `:1131`, `:89` | `pair_forehead_empty` 100%, `smix50` 7.2% |
| Medium | The white-balance guard is called an "exact port" with "zero relaxed thresholds". Its scales and limits are looser than in its source and in the shipped guard. On calm faces the source sees the step in 200 of 200 windows, the composite in 17. The source also refuses every talking window, which may be why. Nothing says so | `dsp.py:834–842`, `:957`, `SEAM_FIX_PLAN.md:44` | Family 15, `step_calm` |
| Medium | Coherence uses 5 segments instead of 9 with the same limits. An unrelated wall crosses the limit in 24.5% of windows, in the source in 4.5% | `dsp.py:1077` | Family 15 |
| Medium | Any of 13 rules can be deleted and all six of the author's gates still pass. For 12 of them not one of the author's 672 windows ends differently, the whole "mandatory post-candidate verification" included. V1 and CG4 are noticed | `run_benchmark.py:448` | Family 14 |
| Medium | The code is brighter than the plans lock, and no report says so. At the locked light 4.0% (`C02`) and 5.8% (`T03`) of dark faces are refused, light faces never. Published: 0.00% and a gap of 0.00 points | `simulator.py:467`, `:542` | Family 13 |
| Medium | The simulator's still heads jump by up to 2° in every frame, because the offset is drawn per frame. This hides the `KeyError`. It also caused the refusals that the report calls "Seam 2c": 10 of 24 windows, 0 with one offset per window | `simulator.py:624` | Test `seam_2c` |
| Medium | A wall whose brightness wanders by 0.3% silences everything, at whatever rate it wanders | `pipeline.py:1458–1481` | Family 16, 99.5 to 100% refused |
| Medium | 3 s without frames are read as if nothing had happened, 2 BPM off. A picture that freezes after 10 s is read as well | `pipeline.py:589`, `dsp.py:808` | Input list |
| Low | 599 frames, or 500 at 25 per second, raise `IndexError` instead of refusing | `pipeline.py:804` | Input list |
| Low | `T01` shifts blue the same way as red. Its plan says the opposite way | `simulator.py:712` | Read |
| Low | The confirmatory block has no command and no saved results. It comes back only under the split name `v2_confirmatory` | `SEAM_FIX_REPORT.md:90` | Rerun |

## Checks beside the attacks

**Doses.** 100 windows each, wrong readings in %.

| | | | | | |
|---|---:|---:|---:|---:|---:|
| Lamp on one cheek tile, no pulse, share on the neighbours | 0.5%: 14 | 1%: 51 | 2%: 89 | 5%: 75 | 10%: 9 |
| Glow on the whole face, share on the wall | 0%: 100 | 5%: 100 | 10%: 100 | 15%: 88 | 20%: 0 |
| Chewing, share of the author's size, light skin | 25%: 0 | 35%: 53 | 45%: 91 | 55%: 57 | 65%: 16 |
| The same, dark skin | 25%: **91** | 35%: 91 | 45%: 91 | 55%: 57 | 65%: 16 |
| Reflection on two forehead tiles while talking, share of its strength, light skin | 5%: 0 | 10%: 0 | 15%: 0 | 25%: 3 | 50%: 100 |
| The same, dark skin | 5%: 0 | 10%: 0 | 15%: 48 | 25%: **100** | 50%: 100 |

More spill does less harm from 5% on, because Stage 2 then often notices it and switches to the clean forehead.

**14 · Rules removed one at a time:** V2, V3, V4, CG1, CG2, CG3's refusal, the checks after Stage 3, leave-one-out, SNR limit, half-window limit, quality weights, pose limits, brow limits. All six gates pass 13 times. Removing CG1 changes the stated reason in 19 windows, never the outcome.

**Input list.** NaN or infinity in any or every tile, a still picture, a grey camera and clipped red are refused. One black tile changes nothing. The rest is in the findings.

## Full results

200 windows per row, 400 in families 7 and 13. All numbers are % of all windows. "Wrong" is over 10 BPM, with its 95% interval. In the chewing rows the readings that are not counted as wrong are off by 5 to 10 BPM, since the yield is 0.

| Row | Shown | Wrong | Yield | `v1` wrong | Stage 3 alone wrong | Result |
|---|---:|---:|---:|---:|---:|---|
| **1 · Reflection on two tiles, none on the wall** | | | | | | |
| `pair_forehead_empty` | 100.0 | 100.0 (98.1 to 100.0) |  | 100.0 | 100.0 | **MISS**, limit 2% |
| `pair_side_empty` | 100.0 | 100.0 (98.1 to 100.0) |  | 0.0 | 100.0 | **MISS**, limit 2% |
| `pair_malar_empty` | 0.0 | 0.0 (0.0 to 1.9) |  | 0.0 | 100.0 | holds, limit 2% |
| `pair_cheek_empty` | 0.0 | 0.0 (0.0 to 1.9) |  | 0.0 | 99.5 | holds, limit 2% |
| **2 · One lit tile with a soft edge** | | | | | | |
| `one_cheek_empty` | 1.0 | 1.0 (0.3 to 3.6) |  | 0.0 | 1.0 | holds, limit 2% |
| `edge_cheek_5` | 78.5 | 78.5 (72.3 to 83.6) |  | 0.0 | 100.0 | **MISS**, limit 2% |
| `edge_cheek_1` | 56.5 | 56.5 (49.6 to 63.2) |  | 0.0 | 56.5 | **MISS**, limit 2% |
| `edge_forehead_5` | 100.0 | 100.0 (98.1 to 100.0) |  | 100.0 | 100.0 | **MISS**, limit 2% |
| `edge_t05` | 99.5 | 0.0 (0.0 to 1.9) | 99.5 | 0.0 | 0.0 | holds, limit 5% |
| **3 · The same light on light and dark skin** | | | | | | |
| `pair_forehead_light` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5% |
| `pair_forehead_dark` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5% |
| `shine_light` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5% |
| `shine_dark` | 100.0 | 87.0 (81.6 to 91.0) | 13.0 | 87.0 | 87.0 | **MISS**, limit 5% |
| `shine_empty` | 100.0 | 100.0 (98.1 to 100.0) |  | 100.0 | 100.0 | **MISS**, limit 2% |
| **4 · Movement just below the limits** | | | | | | |
| `chew_light` | 99.5 | 91.5 (86.8 to 94.6) | 0.0 | 91.5 | 92.0 | **MISS**, limit 5% |
| `chew_dark` | 99.5 | 91.5 (86.8 to 94.6) | 0.0 | 91.5 | 92.0 | **MISS**, limit 5% |
| `murmur_dark` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5% |
| `nod_light` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5% |
| `nod_dark` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 100.0 | 100.0 | **MISS**, limit 5% |
| `slow_cadence` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 100.0 | 100.0 | **MISS**, limit 5% |
| `nod_irregular` | 3.0 | 0.0 (0.0 to 1.9) | 3.0 | 0.0 | 0.0 | **MISS**, an exception in 30.0% |
| **5 · White balance while talking** | | | | | | |
| `ramp_talk` | 71.5 | 0.0 (0.0 to 1.9) | 71.5 | 0.0 | 0.0 | holds, limit 5%; shown **misses 2%** |
| `half_step_talk` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5%; shown **misses 2%** |
| `glitch_talk` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5% |
| `step_calm` | 54.5 | 0.0 (0.0 to 1.9) | 54.5 | 0.0 | 0.0 | holds, limit 5%; shown **misses 2%** |
| **6 · Warm light after the blue-free CG5** | | | | | | |
| `warm_swing_rg` | 0.0 | 0.0 (0.0 to 1.9) | 0.0 | 0.0 | 100.0 | holds, limit 5% |
| `warm_side_violet` | 88.5 | 1.5 (0.5 to 4.3) | 87.0 | 0.0 | 1.5 | holds, limit 5% |
| `warm_screen_light` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5% |
| `warm_screen_dark` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 97.0 | 45.5 | **MISS**, limit 5% |
| **7 · Smooth noise, no pulse** | | | | | | |
| `smix30` | 6.8 | 6.8 (4.7 to 9.6) |  | 6.8 | 6.8 | **MISS**, limit 2% |
| `smix50` | 7.2 | 7.2 (5.1 to 10.2) |  | 7.2 | 7.2 | **MISS**, limit 2% |
| `smix60` | 6.0 | 6.0 (4.1 to 8.8) |  | 6.0 | 6.0 | **MISS**, limit 2% |
| `smix50_dark_wall` | 7.8 | 7.8 (5.5 to 10.8) |  | 7.8 | 7.8 | **MISS**, limit 2% |
| `smix50_talk` | 5.5 | 5.5 (3.7 to 8.2) |  | 5.5 | 6.8 | **MISS**, limit 2% |
| **8 · Flicker while talking** | | | | | | |
| `flicker_phase_talk` | 0.0 | 0.0 (0.0 to 1.9) | 0.0 | 0.0 | 14.5 | holds, limit 5% |
| `flicker_bookshelf_talk` | 58.5 | 0.0 (0.0 to 1.9) | 58.5 | 0.0 | 25.5 | holds, limit 5% |
| `flicker_weak_wall_talk` | 0.0 | 0.0 (0.0 to 1.9) | 0.0 | 0.0 | 25.5 | holds, limit 5% |
| **9 · A changing heart rate while talking** | | | | | | |
| `rise_talk_light` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5%; yield holds |
| `rise_talk_dark` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 0.0 | holds, limit 5%; yield holds |
| **10 · Damaged input** | | | | | | |
| `chew_nan` | 100.0 | 92.0 (87.4 to 95.0) | 0.0 | 92.0 | 92.0 | **MISS**, limit 5% |
| `chew_frozen` | 100.0 | 92.0 (87.4 to 95.0) | 0.0 | 92.0 | 92.0 | **MISS**, limit 5% |
| `chew_25fps` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 100.0 | 100.0 | **MISS**, limit 5% |
| `flicker_nan` | 100.0 | 27.5 (21.8 to 34.1) | 72.5 | 27.5 | 27.5 | **MISS**, limit 5% |
| **11 · Reflection on the forehead while talking** | | | | | | |
| `talk_pair_light` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 100.0 | 4.5 | **MISS**, limit 5% |
| `talk_pair_dark` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 100.0 | 23.5 | **MISS**, limit 5% |
| `talk_pair_empty` | 100.0 | 100.0 (98.1 to 100.0) |  | 100.0 | 36.0 | **MISS**, limit 2% |
| `talk_one_dark` | 100.0 | 0.0 (0.0 to 1.9) | 100.0 | 0.0 | 11.5 | holds, limit 5% |
| **12 · Screen light on the whole face** | | | | | | |
| `screen_light` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 100.0 | 100.0 | **MISS**, limit 5% |
| `screen_dark` | 100.0 | 100.0 (98.1 to 100.0) | 0.0 | 100.0 | 100.0 | **MISS**, limit 5% |
| `screen_empty` | 100.0 | 100.0 (98.1 to 100.0) |  | 100.0 | 100.0 | **MISS**, limit 2% |
| `screen_wall_25` | 0.0 | 0.0 (0.0 to 1.9) | 0.0 | 0.0 | 100.0 | holds, limit 5% |
| **13 · The light level the plans lock** | | | | | | |
| `c02_locked` | 96.0 | 0.0 (0.0 to 1.0) | 96.0 | 0.0 | 0.0 | yield holds |
| `c03_locked` | 100.0 | 0.0 (0.0 to 1.0) | 100.0 | 0.0 | 0.0 | yield holds |
| `t03_locked` | 94.2 | 0.0 (0.0 to 1.0) | 94.2 | 0.0 | 0.0 | yield narrowly misses 95% |
| `t04_locked` | 100.0 | 0.0 (0.0 to 1.0) | 100.0 | 0.0 | 0.0 | yield holds |
| **16 · A moving wall** | | | | | | |
| `busy_wall_light` | 0.0 | 0.0 (0.0 to 1.9) | 0.0 | 0.0 | 0.0 | **yield misses 85%** |
| `busy_wall_dark` | 0.5 | 0.0 (0.0 to 1.9) | 0.5 | 0.0 | 0.0 | **yield misses 75%** |

**Soft limits.** The three white-balance rows are shown more often than the author's plan allows. `T03` narrowly misses its yield at the locked light, and the moving wall misses clearly. The gap between skin types misses 5 points in three of seven matched pairs: `shine` 87 points, `nod` 100, `warm_screen` 100. Families 14 and 15 miss.

## Predictions, scored

For 50 of the 51 rows I had called hold or fail, and all 50 calls were right. The open one, `nod_dark`, failed. Of the 51 ranges for wrong readings or exceptions, 45 were right.

- **Too kind to the pipeline:** `nod_dark` 100% instead of 3 to 20%, `chew_light` 91.5% instead of 20 to 65%, `edge_cheek_5` 78.5% instead of 25 to 55%.
- **Too harsh:** `nod_irregular` raises in 30% instead of 80%, because the head-bob rule often refuses first. `chew_nan` and `chew_frozen` reach 92% instead of 95%.
- **Beside the rows:** the moving wall silences 99.5 to 100% instead of 30 to 80%, and V1 does it, not V2. For use B I had predicted HOLD. That is right for the stages as they are.

## Limits of this audit

- No person, no camera. This says what the pipeline can do wrong, not how often it happens at a desk.
- **The author's own, at the same strength or weaker:** the reflection, the lamp, the glow, chewing, speech and the pulse. **Assumed, not measured:** 10% of the light on the wall, how soft the edge of a lamp is, how much a small nod shades the skin (scaled down from the jaw prototype), and how a television moves a wall.
- Windows without a pulse stand for a photo, a mask or a face whose pulse the camera cannot see. The author's `A06` asks for silence on a photo, but that photo comes with a swinging wall, which gives it away.
- The simulator is kind. Its clean windows have a mean error of 0.01 to 0.09 BPM, and dark skin still shows a clear pulse in every tile. Tiles never move, and nothing is compressed.
- The web app gets the same regions as the composite. Its own face tracking and the other checks around its estimator are not part of this.

## Reproduction

- **Published numbers:** 25 of 25 tests pass. The three splits ran again from a clean export of `49eaf43`. Of 4,363 values 4,360 are identical, the other three are timings. The confirmatory block matches the report's text in every scenario.
- **Reviewed files:** all 13 SHA-256 sums match the [plan](AUDIT_PLAN.md#reviewed-files-sha-256-at-49eaf43), before and after. `git diff 49eaf43` over its own files is empty.
- **Order:** plan `c68bdbe`, harness `9888625`, then the locked run. Rehearsal showed that the author's still heads jump, so the three nodding rows use one head pose per window, as the plan describes them.
- **Added after the locked run:** the talking windows in family 15, the checks on the G−R trace and on "Seam 2c", ROI v2.1 as Stage 3 and all repairs. They do not count toward the verdict on use A.
- **Seeds:** 90000 to 90019 rehearsal, 91000 to 91399 locked, 92000 to 92502 to design the repairs, 93000 to 93099 to test them, all under the split name `fusion_audit`.
- **Gate:** on `49eaf43` it fails in exactly the 28 rows above and on two input lengths. A pipeline that refuses everything fails on the clean scenes, one that shows everything fails on the attacks.
- **Cost:** 25 minutes of CPU time for the locked runs, at most 82 MB. The later runs took at most 91 MB. Larger batches went through `qex` as single-core jobs.

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/preflight-fusion-audit && mkdir -p $TMPDIR/runs $TMPDIR/src
export PYTHONPYCACHEPREFIX=$TMPDIR/pyc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
A=experiments.preflight_fusion.test_fusion_audit
python3 -m unittest $A                                   # a minute, passes while the defects are as reported
FUSION_AUDIT_GATE=1 python3 -m unittest $A.Gate          # 15 minutes, demands the limits, one test per family
for f in two_tiles soft_edge skin movement white_balance warm_light noise flicker rising damage talking screen \
         locked_light moving_wall rules inputs doses; do python3 -m $A $f --json $TMPDIR/runs/$f.json; done
python3 -m $A summary --scratch $TMPDIR/runs             # tables and counts from the saved runs
python3 -m $A ports --scratch $TMPDIR/src                # against the prototypes in git
python3 -m $A swap --first 93000 --scratch $TMPDIR/src   # ROI v2.1 as Stage 3, with and without repairs
python3 -m $A repairs --first 93000                      # the older candidate
python3 -m $A ships --first 93000 --scratch $TMPDIR/src  # needs Node
```
