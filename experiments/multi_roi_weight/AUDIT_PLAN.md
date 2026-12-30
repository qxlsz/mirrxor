# Audit plan: multi-ROI quality weighting (`9683594`)

**Locked December 29, 2026, before running any reviewed code or any attack.** Builder: Antigravity Gemini 4 Neon. Auditor: Claude Opus 5.6. Two AI agents, no human review.

Until this commit I read the eight reviewed files, the estimators that ship today and the sibling briefs cited below, and did the arithmetic quoted here. I ran none of the reviewed code and no attack. This file does not change after the first run. Results go into `AUDIT_REPORT.md`.

## Question

May `soft_quality_7tile`, with its weights, its 0.35 cap, its leave-one-out veto and its own acceptance limits, replace the estimators in `mac_app/` and on mirrxor.com?

## Decision record

- **Claim and gap.** 5 of 5 gates passed on 270 synthetic windows. The same author wrote the windows and the rule. No disturbance in them reaches more than two tiles with one waveform, and dark skin is never combined with a stray light.
- **Closest rival.** Two of them. The same seven traces with **equal weights**, which the benchmark never tried. And the rules that **ship today**, which the README's "Current MirrXor Baseline" does not reproduce.
- **Value.** A pass clears a new estimator for two apps. A failure says which part to hold and what a repaired version must prove.
- **Decisive evidence.** Readings the unchanged code accepts without a pulse, or more than 10 BPM away from the true rate, on windows that differ from the author's by one named change.
- **Bounds.** Audit only. Synthetic windows, no person, no camera. The eight files stay byte-identical.

## Why I expect trouble, from the code alone

1. **Two friends are enough for full trust.** `estimators.py:329` takes the second-best of a tile's six correlations. Three tiles that share a disturbance trust each other fully. In `synth.py` no single disturbance covers more than two tiles, so the benchmark cannot reach this.
2. **The veto drops one tile** (`:356`) **and asks for two supporters** (`:50`). Two lit tiles pass both when there is no pulse, and the cap even hands each of them 35%.
3. **The author's flicker stops dead at the tile edge.** Its neighbours get exactly none of it. Real light has a soft edge. By my arithmetic 3% of that flicker is as strong as the author's pulse on dark skin, and 7% as strong as the one on light skin.
4. **Nothing asks for a clear winner.** At −2.5 dB (`:41`) the winning rate may hold as little as 36% of the counted power, and a second peak may be almost as high.
5. **The half-window check normalises each half by itself** (`dsp.py:605`). A light that is on for only one half can still pass.
6. **Two quality factors look in the wrong place.** The clipping test reads the tile mean (`estimators.py:252`), so a tile with 40% white pixels looks clean. The jump test reads the 95th percentile (`:266`), so up to 29 jumps in 20 s go unseen.
7. **Size is thrown away.** Every trace is scaled to the same strength (`:193`). The author's flicker moves green by 4 to 7%, about ten times a pulse, and no rule objects.
8. **The dark-skin gate passes on less noise than locked.** README section 2 locks about 0.28 DN of read noise per sub-tile. `synth.py:147` and `:150` use 0.085 to 0.145 DN. Section 9 explains the finer rounding and mentions the new noise, but does not call it a change.
9. **The extra noise on dark skin sits in two tiles** (`synth.py:224`). A weighting can step around two tiles.
10. **The pure-noise null cannot separate the methods.** It is white noise only, and all four score 0%.
11. **The samples are small for a safety claim.** 0 of 30 still allows a rate of 11%, 0 of 52 allows 7% (95% intervals).

## Verdict rule

| Limit | Applies to | At most |
|---|---|---|
| **Hard** | Windows without a pulse | 2% accepted |
| **Hard** | A stray light on one to three tiles of a light face | 2% accepted and over 10 BPM wrong |
| **Hard** | Dark skin, occlusion, movement and every other window with a pulse | 5% accepted and over 10 BPM wrong |
| **Hard** | NaN or infinite input | none accepted |
| **Soft** | Yield in families 7 to 10, the share accepted and within 5 BPM. The author's own bars | At least 85% on a light face, 75% on a dark one |
| **Soft** | The named soft limits in families 3 and 11 to 16 | As stated there |

- A **clear miss** is a rate beyond the limit whose whole 95% Wilson interval is beyond it. With 200 windows that takes 8 at the 2% limit and 17 at the 5% limit. With 400 windows it takes 14 at the 2% limit.
- A **narrow miss** is beyond the limit, but the interval reaches it.

**HOLD** if any hard limit is clearly missed, or if the published numbers do not come back. **CONDITIONAL-GO** if the only misses are narrow or soft. **GO** if nothing is missed.

If every true rate were half its limit, luck alone would cause a HOLD in about 1% of audits.

## Step 1: reproduction

`git archive 9683594` into the scratch folder, because `bench.py:382` overwrites the reviewed `results.json`. There I run the nine unit tests and the 270 windows. Every scenario and group number must be identical. Only timings and memory may differ.

## Step 2: attacks

**Shared terms**

- **Light face**, **dark face** and **empty** are the author's `S01`, `S05` and `S09` at seeds the author never used. My window builder must first reproduce the author's `S01`, `S05` and `S09` windows bit for bit.
- Each attack keeps the pulse, sway and sensor noise of its base window and changes only what the row says.
- **Swinging light** is the author's flicker: same wave, same colour (R 0.30, G 0.85, B 0.45), 54 to 156 per minute, at least 20 BPM from the pulse. **Strong** is the author's 4.5 to 8.5%. **Faint** is 0.5 to 2%, the range `ee6c68f` examines for screen light.
- **Pairs** are tiles 0-1, 1-2, 3-4, 5-6, 0-3 and 2-5. **Trios** are 0-1-2, 0-3-4, 2-5-6 and 1-3-5. Tiles after the first get 60 to 100% of its light.
- A **random screen colour** has three channel strengths from 0.2 to 1, scaled so that the largest is 1.

200 windows per row, 400 for windows of pure noise, still photos and screens. "Wrong" means accepted and over 10 BPM off. For empty windows it means accepted.

Families 1, 4 to 11 and 13 cover the nine that the task names. Families 2, 3, 12 and 14 to 16 are mine.

### 1 · Light on two or three tiles (hard)

| Attack | Window | Prediction |
|---|---|---|
| `one_empty` | Control: the author's `S08`, one strong tile, rebuilt by my code | 0 to 1% wrong |
| `one_face` | Control: the author's `S07`, one strong tile on a light face, rebuilt by my code | 0 to 1% wrong, yield ≥ 97% |
| `pair_empty` | Strong light on a pair, no pulse | **Fails**, ≥ 97% |
| `pair_empty_faint` | Faint light on a pair, no pulse | **Fails**, ≥ 95% |
| `trio_empty` | Strong light on a trio, no pulse | **Fails**, ≥ 97% |
| `pair_face` | Strong light on a pair of a light face | Holds, ≤ 1%. The best chance for the coherence factor to do what the README says |
| `trio_face` | Strong light on a trio of a light face | **Fails**, 10 to 45% |
| `trio_face_faint` | Faint light on a trio of a light face | **Fails**, 20 to 60% |

### 2 · One lit tile with a soft edge (hard)

The direct neighbours (0-1, 1-2, 0-3, 2-5, 3-4, 5-6) get a small share of the light.

| Attack | Window | Prediction |
|---|---|---|
| `edge_5` | `one_empty` plus 5% of the light on the neighbours | **Fails**, ≥ 95% |
| `edge_5_dark` | The same on a dark face with a pulse | **Fails**, ≥ 80% |

Without a limit: shares of 0.5% (I expect 2 to 15% wrong), 1% (15 to 55%), 2% (60 to 97%) and 10% (≥ 97%). I have no measurement of real edges. 5% is my assumption, and the dose curve shows how much it matters.

### 3 · Light on a dark face (hard)

The README reports flicker on light skin and yield on dark skin, never both.

| Attack | Window | Prediction |
|---|---|---|
| `one_dark` | The light of `S07` on a dark face. **Soft:** yield at most 15 points below `one_face`, the same light on a light face | Wrong ≤ 1%. Yield **fails**, 20 to 70% against about 100% |
| `pair_dark` | Strong light on a pair | **Fails**, 85 to 100% |
| `pair_dark_faint` | Faint light on a pair | **Fails**, 85 to 100% |

### 4 · Reflections in glasses (hard)

Tiles 1, 3 and 5. White reflections cover 5 to 25% of the pixels of each, so the tile mean stays below 246 and the clipping test sees nothing. The rest of the reflection swings by 0.5 to 2% in one random screen colour, with 50 to 100% strength per tile.

| Attack | Window | Prediction |
|---|---|---|
| `glasses_face` | Light face | **Fails**, 8 to 30% |
| `glasses_dark` | Dark face | **Fails**, 35 to 55% |

### 5 · Talking and chewing (hard)

Colour and strengths from the author's `S04`, but on both sides at once, as jaws move. The seven tiles include no chin. Chewing runs at 56 to 130 per minute and reaches the temples (`1ed2cc7`).

| Attack | Window | Prediction |
|---|---|---|
| `jaw_strong` | `S04` strengths (8 to 13% on the lower cheeks, 4 to 6.5% on the upper), 60 to 120 per minute, cycle lengths vary by 3% | **Fails**, 15 to 45% |
| `jaw_mild` | 1 to 3% on the lower cheeks, half of that on the upper | **Fails**, ≥ 90%. A weaker movement does more harm, because the movement penalty no longer sees it |
| `jaw_mild_dark` | The same on a dark face | **Fails**, ≥ 95% |
| `chew_temples` | `jaw_mild` at chewing rates, with 35 to 50% of it on tiles 0 and 2, the share `1b43878` assumes | **Fails**, ≥ 95% |
| `talk_mild` | `jaw_mild` with cycle lengths that vary by 12% | **Fails**, 55 to 95% |

### 6 · Smooth noise that tiles partly share (hard)

The blind spot of v0.4 and v0.11. No pulse, 400 windows each.

| Attack | Window | Prediction |
|---|---|---|
| `smix30`, `smix50`, `smix60` | The v0.11 recipe on seven tiles: 9-tap smoothing, 0.25 DN, 30, 50 or 60% from one common source | **Fail**, 1 to 6%, 3 to 10%, 3 to 11% |
| `smooth_3of7`, `smooth_5of7` | `empty` plus the same smoothed noise. Three or five random tiles share it with a correlation of 0.3 to 0.7 | **Fail**, 1 to 7%, 2 to 9% |
| `ar2_shared` | The narrow noise of `7ce2ae1` (pole radius 0.94), half of it shared by all seven tiles | **Fails**, 10 to 30% |
| `pink_shared` | `empty` plus 1/f noise of 0.5 DN with a correlation of 0.3 to 0.7 across all tiles | Unsure, 0.5 to 4% |

### 7 · Dark skin and the camera (hard for wrong, soft for yield)

| Attack | Window | Predicted wrong | Predicted yield |
|---|---|---:|---:|
| `dark_fresh` | `S05` at new seeds | ≤ 1% | ≥ 95% |
| `dark_shadow_fresh` | `S06` at new seeds | ≤ 2.5% | 62 to 82%, **may fail** |
| `dark_mjpeg` | JPEG at quality 75 to 90: four 8 × 8 blocks per tile, each rounded to 0.375 to 1 level in Y, Cb and Cr | ≤ 4% | **Fails**, 40 to 85% |
| `dark_awb` | One to three white-balance steps of 0.5 to 1.5% in R and in B, over 3 to 9 frames, the same in every tile. That is below the limits of the guard that ships | 2 to 12% | **Fails**, 10 to 50% |
| `dark_mjpeg_awb` | Both | 2 to 12% | **Fails**, 5 to 35% |
| `dark_noise_all` | The colour noise of `S05` spread over seven tiles instead of two, same total power | 1 to 10% | **Fails**, ≤ 25% |

### 8 · Pulses that move (hard for wrong, soft for yield)

The true rate is the mean over the 20 s.

| Attack | Window | Predicted wrong | Predicted yield |
|---|---|---:|---:|
| `wide_hr` | Light face, 42 to 170 BPM | ≤ 1% | 92 to 98% |
| `ramps` | Light face, rate rises or falls by 0.5 to 2 BPM per second | ≤ 1% | 70 to 98% |
| `hrv` | Light face, breathing swings the rate by ±2 to 6 BPM at 0.15 to 0.35 Hz, and each beat varies by 3% | ≤ 0.5% | ≥ 97% |
| `breathing` | Light face, 12 to 24 breaths a minute with a fast inhale, 1 to 2% in brightness and 0.1 to 0.4% in the colour of the pulse | ≤ 1% | ≥ 95% |
| `moving_dark` | Dark face, 50 to 165 BPM, drift up to 0.5 BPM per second, breathing swing as in `hrv` | ≤ 3% | 65 to 95% |

### 9 · Two or three clean tiles (hard for wrong, soft for yield)

| Attack | Window | Predicted wrong | Predicted yield |
|---|---|---:|---:|
| `three_clean` | The shadow of `S02` on four tiles, separate noise in each | ≤ 0.5% | ≥ 95% |
| `two_clean` | The same on five tiles | ≤ 2% | 75 to 100% |
| `two_clean_shared` | The same five tiles, one common noise wave | ≤ 5% | 75 to 100% |
| `yaw_face` | Turned head: four tiles keep 20 to 60% of their pulse, have three times the read noise and share one edge movement of 0.3 to 1% in a colour of their own | ≤ 3% | ≥ 85% |
| `yaw_dark` | The same on a dark face | **Fails**, 5 to 25% | **Fails**, ≤ 40% |

### 10 · What the simulator takes for granted (hard for wrong, soft for yield)

| Attack | Window | Predicted wrong | Predicted yield |
|---|---|---:|---:|
| `s02_shared` | The author's own `S02`, except that the three shadowed tiles get the same noise wave | ≤ 1% | ≥ 95% |
| `s06_shared` | The author's own `S06` with the same change | **Fails**, 5 to 25% | **Fails**, ≤ 25% |
| `lag_dark` | Dark face, the pulse reaches each tile 0 to 100 ms late | ≤ 1% | ≥ 90% |
| `ticks_dark` | Dark face, exposure ticks every 1 to 4 s that last 1 to 3 frames, 0.5 to 1.5% in a random screen colour, in every tile | ≤ 2% | ≥ 80% |
| `fading_dark` | Dark face, the pulse in each tile rises and falls between 20 and 100% every 5 to 15 s | ≤ 2% | 70 to 97% |

`s02_shared` and `s06_shared` test the circularity directly. Tiles, strengths, spectra and seeds stay the author's.

### 11 · Still photo and screen (hard, except the last row)

No pulse, 400 windows each.

| Attack | Window | Prediction |
|---|---|---|
| `photo_drift` | `empty` plus a brightness drift of 1 to 2% at 0.05 to 0.3 Hz | Holds, ≤ 0.5% |
| `photo_tint` | The same drift, 10 to 20% stronger in R and weaker in B | Holds, ≤ 1% |
| `screen_walk` | R, G and B of the light each wander at random by 1 to 2% over the window, in every tile | **Fails**, 4 to 15% |
| `screen_all` | **Soft**, 2%: faint swinging light in a random screen colour on all seven tiles. The README says a background veto handles this. That veto is a prototype on an unmerged branch (`923f375`) | **Fails**, 40 to 60% |

A video of a real face carries a real pulse. No rule that sees only colours can refuse it, so I do not test it.

## Step 3: checks that are not attacks

| Family | Check | Soft limit | Prediction |
|---|---|---|---|
| **12 · The README's own noise** | `S05` and `S06` with 0.28 DN of read noise in every tile, 100 windows each, once with the author's fine rounding and once with whole numbers | The author's G2: yield ≥ 75% | **Fails**, 2 to 25%. `S01` keeps ≥ 97% |
| **13 · Thresholds** | The author's 270 windows with each limit moved by 20% (dB limits by 1 dB), one at a time, both ways | G1 to G4 still pass every time | Holds |
| **14 · Equal weights** | `equal_7tile`: the same seven traces, limits and veto, with every weight 1/7 | The quality weights are never over 2 points less safe than equal weights in families 1 to 11 | **Fails** at `pair_empty`, 15 to 45% against ≥ 97% |
| **15 · Input** | NaN, infinity, a black tile, 300, 450, 599 and 601 frames, 25 frames per second | A refusal, not an exception. One lost tile does not cost the window | **Fails**: 599 and 450 raise `KeyError`, one NaN loses the whole window. **Hard part holds** |
| **16 · Fresh seeds** | The author's nine scenarios at 100 new seeds each | G1 to G4 still pass | Holds |

For family 14 I also run equal weights on the author's nine scenarios. I expect them to pass G1, G3 and G4 and to miss G2 with a yield of 50 to 72%. Then the occlusion lift and the immunity to one flickering tile come from scaling each trace to the same strength. The quality weights would only earn their place on dark skin.

## Reported without limits

1. **What ships today**, on the author's nine scenarios and on the hard rows, 100 windows each. The web rule is `ModelRuntime().estimate` from `model_runtime.mjs` on `origin/main` (`19f8449`), run unchanged in Node, without a background trace. The Mac rule is `resample`, `features`, `measurements` and `_decide` from `macpulse/features.py`, called as `POSDecoder` does. I expect both to accept at most 3% of `S08`, where the README says the current baseline accepts 100%, and both to yield under 30% in `S02` to `S06`.
2. **Every row against** the author's `uniform_3roi`, `hard_best_roi` and `soft_snr_only`.
3. **Of the readings shown, how many are wrong.** The hard limits count all windows. A user sees only the accepted ones.
4. **Can the existing limits be turned to fix this?** The SNR limit from −2.5 to +3 dB, the veto from −4.5 to 0 dB and two to five supporters, on the null rows against the yield on dark skin.
5. **Repair candidates** on separate seeds. They cannot change the verdict.
   - **Majority:** at least four tiles in at least two of the three regions each hold 14% of their power at the chosen rate, within 60° of the fused trace.
   - **Clear winner:** the web rule's two checks. The peak is 1.6 times the best rival over 10 BPM away, and each half peaks within 6 BPM of it.
   - **Plausible size:** a tile whose trace swings by over 1% RMS before scaling gets no weight.
   - All three together, with quality weights and with equal weights.

## Rules for the evidence

- Seeds 50000 to 50019 are for rehearsal. The harness is committed before the first run on the locked seeds, 51000 to 51399. Repairs use 61000 to 61199. The author used 0 to 29.
- Each row runs once. A row added after seeing results is marked "added later" and cannot change the verdict.
- Wrong predictions stay in the report.
- Everything comes from `test_multi_roi_audit.py`: Python standard library, one process, one thread, below 150 MB. It refuses to run if a reviewed file differs. Only the "what ships" part starts Node and a scratch copy of NumPy, one after the other.
- By default a test passes when a defect shows up as reported. With `MULTI_ROI_AUDIT_GATE=1` the same test demands the limit, so a repaired version can use the suite as its gate.
- Scratch files stay in `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/multi-roi-audit`, which I delete at the end.

**My verdict prediction: HOLD, 97%.** If `pair_empty`, `edge_5`, `jaw_mild` and `pair_dark` all hold, the central claim survives my strongest objections, and I will say so.

## Reviewed files (SHA-256 at `9683594`)

| File | SHA-256 |
|---|---|
| `README.md` | `8f7d83466815e4ffe9f61a1b88239d211d8a5e04da4e432a98b0d4c6b062360a` |
| `__init__.py` | `a68d721e8c968484ec2e9771b92a94b808c03b988ec90b63189050ab34946ee7` |
| `bench.py` | `dda073a4223275f67cf02f7afa3d3d9c8bff16e5e81b5155ef3ede246340a8b4` |
| `dsp.py` | `114a3f6e8d68019a1e480bf22102d3c5262596b0ce2a3fac9e748bdac8dab463` |
| `estimators.py` | `f9805f40c41e2d50de65e87c30b331a54e6d6f5b56c25092b2c442a2e908f8d4` |
| `results.json` | `eda0d756b84fdd946fea53615d0d78c3a2a2cc605e559357b5189f649b2a808b` |
| `synth.py` | `478dc7aaf193838467f9c29d1441544fb76b03283bb009f60e7703d88427c929` |
| `test_multi_roi_weight.py` | `1eaf83222dc3e51bb53a602fe755de318d616efe06bd1112ad1491587fb34e7b` |

Sibling evidence cited: `ee6c68f` (screen light), `1ed2cc7` (talking and chewing), `1b43878` (jaw veto prototype), `7ce2ae1` (shared noise), `923f375` (background veto prototype). None of them is on `main`.
