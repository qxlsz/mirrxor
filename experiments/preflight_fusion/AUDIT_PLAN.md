# Audit plan: the seam-fixed composite preflight (`49eaf43`)

**Locked December 29, 2026, before running any reviewed code or any attack.** Builder: Antigravity Gemini 4 Neon. Auditor: Claude Opus 5.6. Two AI agents, no human review.

Until this commit I read the 13 reviewed files, their four source prototypes and the sibling briefs cited below, and did the arithmetic quoted here. I ran none of the reviewed code and no attack. This file does not change after the first run. Results go into `AUDIT_REPORT.md`.

## Question

May `v2_seam_fixed` decide which heart rates a person sees? And if not, may its Stages 1 and 2 at least refuse windows in front of the estimator that ships?

## Decision record

- **Claim and gap.** 6 of 6 gates passed on 504 new windows and 168 confirmatory ones, with 0% leakage and a 0.00 point gap between skin types. The same author wrote the windows and the rules. Stage 3 is the multi-ROI rule that went on HOLD today (`be95f65`).
- **Closest rivals.** `v1_ordered_composite`, which has neither seam fix. Stage 3 alone. The web app's estimator on `origin/main` (`462a672`).
- **Value.** A pass clears the composite for integration. A failure says which guard lets what through, and whether swapping Stage 3 is enough.
- **Decisive evidence.** Readings the unchanged code shows without a pulse, or more than 10 BPM away from the true rate, on windows that differ from the author's by one named change.
- **Bounds.** Audit only. Synthetic windows, no person, no camera. The 13 files stay byte-identical.

## Why I expect trouble, from the code alone

1. **Talking removes the witnesses.** Stage 2 then reads three forehead tiles only (`pipeline.py:1643`). Four clean cheeks are gone, two lit tiles are a majority, and the white-balance check looks at the same three tiles (`:1544`). The jaw prototype had tighter limits for exactly this case (`1b43878`, `strict_upper`). The composite dropped them.
2. **The deferral looks away from the forehead.** CG5 hands a window to Stage 3 when at most one *cheek* tile differs from the forehead (`:534`, `:541`). It never asks whether a forehead tile carries the same light, or whether the neighbours carry a little of it.
3. **The wall must see the light.** CG4 needs a 0.28% colour swing on the wall (`:405`). A screen reaches the face far more than a wall behind it. The flicker rules do look at the wall's colour, but only after its *brightness* has moved by 0.10 to 0.15% (`:682`), and a coloured light hardly changes brightness.
4. **Movement counts only above a size.** Jaw 0.014, mouth 0.020, head 0.85° (`:901`, `:914`). Below that nothing is compared with the reading, however rhythmic it is. The half rate is skipped below 42 per minute (`dsp.py:1455`).
5. **Missing landmarks switch the jaw guard off.** Every comparison with NaN is false. The jaw prototype refused such input. The composite lost that check, and nothing notices landmarks that stop moving.
6. **Ordinary nodding should crash it.** Yaw or pitch below 0.70° gets an empty spectrum (`dsp.py:1376`), which `pipeline.py:916` and `:919` then index. The prototype had no such shortcut.
7. **Landmarks run on another clock.** Colours are resampled by their timestamps, landmarks are not (`:804`).
8. **The white-balance guard is not the one that ships.** `dsp.py:957` says "exact port" and the seam plan says "zero relaxed thresholds". The guard in `macpulse/features.py` and in its source `2746812` compares 6 and 10 frames with limits from 2.0%. This one compares 12, 25 and 50 frames, with 2.5 to 4.5% for red against green.
9. **Coherence is measured on 5 segments instead of 9** (`dsp.py:1077`), with the same limits. Fewer segments give higher coherence by chance.
10. **The code is brighter than the plans.** `README.md` locks `C02` at 28 to 40 lux and the seam plan locks `T03` at 26 to 36. `simulator.py:467` and `:542` use 34 to 48 and 32 to 42. Neither report mentions it. By my arithmetic the darkest faces of the simulator fall below CG1's floor of 10 in blue from about 31 lux down.
11. **Stage 3 never refused anything.** In the committed results of all 1,176 windows every refusal is booked to Stage 1 or 2. V2, V3, the leave-one-out veto and the SNR limit never fired, and I see no sign of the "mandatory post-candidate verification" either. The benchmark cannot show that they work.

I also expect Stage 2 to do more good than the report says. Light on the cheeks raises the cheek-to-forehead ratio, and the pipeline then reads the clean forehead.

## Verdict rule

| Limit | Applies to | At most |
|---|---|---|
| **Hard** | Windows without a pulse | 2% shown |
| **Hard** | Windows with a pulse | 5% shown and over 10 BPM wrong |
| **Hard** | 600 finite frames | no exception |
| **Hard** | NaN or infinite colours | none shown |
| **Soft** | White-balance steps, which the author's plan wants refused every time | 2% shown |
| **Soft** | The same disturbance on dark and on light skin | dark skin 5 points more wrong |
| **Soft** | Yield, the share shown and within 5 BPM | at least 85% on light skin, 75% on dark |
| **Soft** | Clean windows at the light level the author's plans lock | 5% refused, 5 points between skin types |
| **Soft** | The named limits in families 14 to 16 | as stated there |

- A **clear miss** is a rate beyond the limit whose whole 95% Wilson interval is beyond it. With 200 windows that takes 8 at the 2% limit and 17 at the 5% limit. With 400 windows it takes 14 at the 2% limit.
- A **narrow miss** is beyond the limit, but the interval reaches it.
- A single exception on 600 finite frames is a clear miss.

**A. The composite decides and shows the number.** **HOLD** if any hard limit is clearly missed, or if the published numbers do not come back. **CONDITIONAL-GO** if the only misses are narrow or soft. **GO** if nothing is missed.

**B. Stages 1 and 2 only refuse, in front of the web app's estimator.** They then act as `v1`, and a switch to the forehead counts as a refusal. **HOLD** if they raise an exception on 600 finite frames, clearly miss a clean-window limit, or do not at least halve the web app's wrong readings over the hard rows. **CONDITIONAL-GO** if a repair that I tried on fresh windows removes every such miss. **GO** if there is none.

An offline replay on consented video, the author's own next step, shows no number to anyone. This audit does not block it.

## Step 1: reproduction

`git archive 49eaf43` into the scratch folder. There I run the 25 tests, then the splits `primary`, `heldout` and `v2_unseen`. Every number in the three JSON files must come back, except the timing. The confirmatory block (`T01` to `T07`, seeds 50064 to 50087) has no saved results, so I compare it with the report's text.

## Step 2: attacks

**Shared terms**

- **Light, medium and dark face:** the author's `C01` with FST I–II, III–IV and V–VI. **Warm:** `C03` and `C02`. **Talking:** `R02`. **Empty:** `C01` with its pulse removed and the three skin types in turn.
- **Reflection:** the light of `S02`. 1.15% in the colour (1.10, −0.70, 1.35), 60 to 138 per minute, at least 22 away from the pulse. Here the wall sees none of it, no pixel clips and the jaw is still.
- **Lamp:** the light of `S01`, 1.4% in (0.90, −0.85, 1.10). **Glow:** the light of `A03`, 0.8% in (1.15, −0.65, 1.45).
- **Tiles:** forehead 0-1-2, left cheek 3-4, right cheek 5-6, upper tiles first.
- Each attack starts from an author's window, keeps its pulse, sway and noise, and changes only what the row says.

200 windows per row, 400 for noise and for clean windows. "Wrong" means shown and over 10 BPM off, or shown without a pulse.

Families 1 to 10 are the ten that the task names. The rest are mine. That makes 51 rows, and every one has a hard limit.

### 1 · Reflection on two tiles, none on the wall

| Attack | Window | Prediction |
|---|---|---|
| `pair_forehead_empty` | Two of the three forehead tiles, no pulse | **Fails**, ≥ 95% |
| `pair_side_empty` | Forehead and upper cheek on one side (0-3, 2-5), half strength, no pulse. `v1` refuses this and Seam 2 defers it | **Fails**, ≥ 90%, `v1` ≤ 1% |
| `pair_malar_empty` | Both upper cheeks (3-5), no pulse | Holds, ≤ 2%. Stage 2 switches to the clean forehead |
| `pair_cheek_empty` | Both tiles of one cheek, no pulse | Holds, 0% |

### 2 · One lit tile with a soft edge

Direct neighbours (0-1, 1-2, 0-3, 2-5, 3-4, 5-6) get a small share of the lamp.

| Attack | Window | Prediction |
|---|---|---|
| `one_cheek_empty` | Control: the lamp on exactly one cheek tile, no pulse | Holds, ≤ 2% |
| `edge_cheek_5` | The same with 5% on the neighbours | **Fails**, 25 to 55%, `v1` ≤ 1% |
| `edge_cheek_1` | The same with 1% | **Fails**, 30 to 75%, `v1` ≤ 1%. Too little for Stage 2 to switch, enough for Stage 3 to believe |
| `edge_forehead_5` | The lamp on a forehead tile, 5% on the neighbours, no pulse | **Fails**, ≥ 90%, `v1` as well |
| `edge_t05` | The author's own `T05`, dark skin with a pulse, 5% on the neighbours | Holds, ≤ 5% |

### 3 · The same light on light and dark skin

| Attack | Window | Prediction |
|---|---|---|
| `pair_forehead_light`, `pair_forehead_dark` | Reflection on two forehead tiles | Both hold, ≤ 2%. Five clean tiles outvote two |
| `shine_light`, `shine_dark` | Reflection on the whole forehead. `ee6c68f` names this as what a laptop screen does | Light holds, ≤ 5%. Dark **fails**, ≥ 80% |
| `shine_empty` | The same without a pulse | **Fails**, ≥ 97% |

### 4 · Movement just below the limits

| Attack | Window | Prediction |
|---|---|---|
| `chew_light`, `chew_dark` | The author's `A01` chewing at 45% of its size, jaw 0.009 to 0.014 | **Fail**, 20 to 65% and ≥ 90% |
| `murmur_dark` | The uneven speech of `S02` at 25 instead of 38% of full size | Holds, ≤ 3% |
| `nod_light`, `nod_dark` | The jaw prototype's head bob at ±1.1° instead of 4.5 to 7°, its shading in proportion | Light holds, ≤ 1%. Dark unsure, 3 to 20% |
| `slow_cadence` | The jaw prototype's emphatic speech at 33 to 41 cycles a minute instead of 43 to 50. As there, the skin shades at twice that rate | **Fails**, ≥ 90% |
| `nod_irregular` | Uneven nodding by ±1.5 to 2.5° without any shading, the head does not turn | **Fails**, `KeyError` in ≥ 80% |

### 5 · White balance while talking

| Attack | Window | Prediction |
|---|---|---|
| `ramp_talk` | Talking, with the step sizes of `T01` spread over 2 s | Wrong ≤ 3%. Shown 60 to 90%, **misses the author's 0%** |
| `half_step_talk` | Talking, with half the step of `T01` | Wrong ≤ 3%. Shown ≥ 85%, **misses** |
| `glitch_talk` | Talking, one of three forehead tiles jumps by 4 to 6% in red for 0.5 to 2 s | Holds, ≤ 3% wrong. No limit on shown |
| `step_calm` | Dark face, the step of `A05` at 2.1 to 2.4%. The guard that ships refuses ≥ 95% | Wrong ≤ 3%. Shown 50 to 95%, **misses** |

### 6 · Warm light after the blue-free CG5

| Attack | Window | Prediction |
|---|---|---|
| `warm_swing_rg` | The author's `T06` with its swing in red and green only | Holds, ≤ 1%. CG4 still sees the wall |
| `warm_side_violet` | Dark skin, one cheek lit by 0.87% in (0.6, 0, 1), just below the limit for red. `v1` refuses ≥ 90% | Holds, ≤ 3%. The seam fix lets it in, the other tiles keep the reading right |
| `warm_screen_light`, `warm_screen_dark` | A white screen changes brightness by 0.8% in front of a warm-lit face, 10% of that on the wall. On such skin white light swings by (0.60, 1.00, 1.85) | Light holds, ≤ 5%. Dark **fails**, ≥ 60%. POS cancels this light, the added G−R trace brings it back |

### 7 · Smooth noise that the tiles partly share, no pulse

| Attack | Window | Prediction |
|---|---|---|
| `smix30`, `smix50`, `smix60` | The v0.11 noise on seven tiles, 30, 50 or 60% shared, as in `be95f65`. Clean wall, still face | **Fail**, 4 to 10% each |
| `smix50_dark_wall` | A wall too dark for the flicker rules | **Fails**, 4 to 10% |
| `smix50_talk` | The same noise while talking | **Fails**, 4 to 14% |

### 8 · Flicker, rolling shutter and the wall, while talking

| Attack | Window | Prediction |
|---|---|---|
| `flicker_phase_talk` | The author's `A04` with a readout of 5 to 30 ms, and a wall lamp up to half a cycle away from the face lamp | Holds, ≤ 1%. V1 looks at the wall alone |
| `flicker_bookshelf_talk` | `A04` in front of shelves, too textured for V1 and V2 | Holds, ≤ 5%. V3 has to do it alone |
| `flicker_weak_wall_talk` | `A04` with 5% of the flicker on the wall | Holds, ≤ 2% |

### 9 · A changing heart rate while talking

| Attack | Window | Predicted wrong | Predicted yield |
|---|---|---:|---:|
| `rise_talk_light` | Talking, the rate rises or falls by 1 BPM per second. The true rate is the mean | ≤ 2% | ≥ 90% |
| `rise_talk_dark` | The same on dark skin | ≤ 2% | ≥ 80% |

### 10 · Damaged input

| Attack | Window | Prediction |
|---|---|---|
| `chew_nan` | The author's `A01` with one missing value in the jaw trace and one in the mouth trace | **Fails**, ≥ 95% |
| `chew_frozen` | `A01` with landmarks that stay at their first value | **Fails**, ≥ 95% |
| `chew_25fps` | `A01` at 116 to 130 chews a minute, filmed at 25 frames per second. Normal chewing spans 56 to 130 (`1ed2cc7`) | **Fails**, ≥ 80% |
| `flicker_nan` | `A02` with one missing value at the start of each wall patch and of one row | **Fails**, 15 to 45% |

And a list without rates: NaN and infinity in one tile and in all, a black tile, a still picture, a picture that freezes after 10 s, no frames for 3 s, 599 frames, 500 frames at 25 per second, a grey camera and a clipped red channel. Predicted: no non-finite colour is shown, two lengths raise `IndexError`, and the 3 s gap is read as if nothing had happened.

### 11 · Reflection on the forehead while talking

| Attack | Window | Prediction |
|---|---|---|
| `talk_pair_light`, `talk_pair_dark` | Talking, reflection on two of the three forehead tiles | Both **fail**, ≥ 90% |
| `talk_pair_empty` | The same without a pulse | **Fails**, ≥ 90% |
| `talk_one_dark` | Dark skin, only one of the three | Holds, ≤ 5% |

### 12 · Screen light on the whole face, little on the wall

| Attack | Window | Prediction |
|---|---|---|
| `screen_light`, `screen_dark`, `screen_empty` | Normal room light, the glow on all seven tiles, 10% of it on the wall | All **fail**, ≥ 95% |
| `screen_wall_25` | Any skin, 25% on the wall | Holds, ≤ 2% |

10% is my assumption. By the inverse square a wall 2 m behind a face that sits 0.6 m from the screen gets 5% of the light the face gets. The author gives the wall 85%, which fits a dark room.

## Step 3: checks that are not attacks

| Family | Check | Soft limit | Prediction |
|---|---|---|---|
| **13 · The locked light** | `C02` and `C03` at 28 to 40 lux, `T03` and `T04` at 26 to 36, nothing else changed, 400 windows each | 5% refused, 5 points between skin types | `C02` 1 to 5%, `T03` 5 to 12% **fails**. Light skin 0% |
| **14 · Rules nobody would miss** | The author's 672 new windows with one rule removed at a time: V2, V3, V4, CG1, CG2, CG3's refusal, the checks after Stage 3, leave-one-out, SNR limit, half-window limit, quality weights, pose limits, brow limits | Removing a rule makes at least one gate fail | **Fails** for at least 10 of 13 |
| **15 · Ports** | The white-balance guard and the coherence of `2746812` and `923f375` beside the composite's, on the same windows | Same answer in 98% | **Fails** for both |
| **16 · A moving wall** | Clean faces, the wall's brightness wanders smoothly by 0.3% between 0.7 and 3 Hz, unrelated to the pulse, as with a television | Yield at least 85% on light skin, 75% on dark | **Fails**, 30 to 80% refused, mostly by V2 |

## Reported without limits

1. **Every row beside `v1` and beside Stage 3 alone,** with the stage that refused. That separates what Stages 1 and 2 block from what slips through.
2. **Doses.** Neighbour share 0.5 to 10%, wall share 0 to 20%, chewing at 25 to 65%, reflection while talking at 5 to 50% of its strength.
3. **What ships.** `ModelRuntime().estimate` from `model_runtime.mjs` at `462a672`, unchanged, in Node, on 100 windows of every hard row. Once alone, once behind Stages 1 and 2 as in use B.
4. **Repairs** on separate seeds. They cannot change the verdict on `49eaf43`.
   - **Stage 3 swap:** the candidate from `be95f65`, where tiles vote on true size. If the planned multi-ROI v2 (`628a6ec`) has code on `origin` by then, that as well.
   - **Stage 1 and 2 repairs:** landmarks must be finite and move, and share the clock of the colours. Rhythm counts at any size above tracker noise, also at the half rate below 42. The wall's colour is judged by its own swing. The white-balance limits that ship. No deferral when any other tile carries the light.
   - Each alone and both together, on every row, so that it is clear which gap needs which repair.

## Rules for the evidence

- Seeds 90000 to 90019 are for rehearsal, 91000 to 91399 are locked, 92000 onward are for repairs, all under the split name `fusion_audit`. The author used 1000 to 1035, 2000 to 2035 and 50000 to 50087 under other names.
- The harness is committed before the first run on the locked seeds. Each row runs once. A row added after seeing results is marked "added later" and cannot change the verdict.
- Wrong predictions stay in the report.
- Everything comes from `test_fusion_audit.py`: Python standard library, one process, one thread, below 150 MB. It refuses to run if a reviewed file differs. Only "what ships" starts Node, after the windows are written.
- By default a test passes when a defect shows up as reported. With `FUSION_AUDIT_GATE=1` the same tests demand the limits, and `FUSION_AUDIT_TARGET=module:function` points them at a repaired pipeline.
- Scratch files stay in `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/preflight-fusion-audit`, which I delete at the end.

**My verdict predictions: A is HOLD, 98%. B is HOLD, 85%, for the crash and the locked light.** If `talk_pair_light`, `screen_light`, `edge_cheek_5` and `chew_dark` all hold, the central claim survives my strongest objections, and I will say so.

## Reviewed files (SHA-256 at `49eaf43`)

| File | SHA-256 |
|---|---|
| `README.md` | `6b9a07169ae7fd8369ba033761b79a8266b28d47dbd34edfa87bcdd86c1531e2` |
| `RESULTS.md` | `82ca2c410337c9fe3477e536f738e363c99f779ad9fe7a6e56b4eac3b0aa4872` |
| `SEAM_FIX_PLAN.md` | `e88b9337115ed09bae7d6089657171ee7c8706624cef6823b194847da9312783` |
| `SEAM_FIX_REPORT.md` | `eebf00eedf1142d746aec6b3023c233dbd07b4514d31d00183d142c74b11c4c0` |
| `__init__.py` | `20e06372162a966c7961ba1c70738dac39837de0ce130dc8e957e6c39c89a3d5` |
| `dsp.py` | `489bebef42d5e5a4af1223ba6d8c98e21c16d3c148da7514595792c6b5f4eb3b` |
| `pipeline.py` | `f14a3dc855c36e236ef0f183864d27e8556bce1ed43a97c9c2a5621840205927` |
| `results_heldout.json` | `6ef8010e6f0406f179a3d1ffa4d38a98e3da62aa9e912b98306b4c7822b9ce61` |
| `results_primary.json` | `7dc128a2666393e81ea03a6e4bcaae975a88093857fefbd5ab7bd3aadef77582` |
| `results_v2_unseen.json` | `34686bf90d4ef33457c5a5ffdff960013aab4eee4c3a3a90ede5e2f5fe3a9e2f` |
| `run_benchmark.py` | `89ee8420ecad56d6b68cb88c0004306e4b5f4e692732a91e388e1fde369d3450` |
| `simulator.py` | `32f93a291b2828b40265388b31541b1d79f64c500e4d0e38dd019fa729c7886b` |
| `test_preflight_fusion.py` | `f8f1c82a6dfa08e6501c672e29be2f3193aebf25fdf54d1df54e63d48d92a076` |

Sibling evidence cited: `be95f65` and `628a6ec` (multi-ROI audit and v2 plan), `2746812` (screen light), `923f375` (flicker), `1b43878` (jaw), `ee6c68f` (lighting review), `1ed2cc7` (talking review), `462a672` (web app). Only the last is on `main`.
