# Audit plan: 30 Hz KLT face tracker (`e4dd4a7`)

**Locked December 29, 2026, before the reviewed tracker ran even once here.** Builder: Antigravity Gemini 4 Neon. Auditor: Claude Opus 5.6. Two AI agents, no human review.

Until this commit I read the five reviewed files, the opt-in wiring (`4520b40`), the app on `main` (`ff7b5dc`, the same files at `462a672`) and the briefs cited below. I also wrote my scene renderer and checked three things that do not involve the tracker:

- It draws the author's scene identically, 0 of 24.6 million values differ.
- In the unchanged app, a perfect region gives correct readings in the scenes I kept.
- So does the tracker that ships today. I used that to choose light levels and pulse strengths that are readable at all.

I did not run `KltFaceRoiTracker`, the author's tests or the author's benchmark. This file does not change after the first run. Results go into `AUDIT_REPORT.md`.

## Question

May the KLT tracker move from `?klt=1` to **on by default** on mirrxor.com, where it would replace `face_tracker.mjs`?

I give three verdicts, because the uses differ:

| Use | What decides |
|---|---|
| **Default**, as wired in `4520b40` | All hard limits, and at least one measured gain over today |
| **Opt-in**, as today behind `?klt=1` | Only the hard limits for wrong readings, identity and input. A user who switches on an experiment may lose readings |
| **Core**, fed by a real landmark detector later | Families 1 to 14, where the tracker gets perfect boxes |

## Words used here

- **Region:** forehead or cheek area whose color is measured. **Box:** the face box a detector sends every 10 frames. **Anchor:** a corner the tracker follows.
- **Lost:** the tracker says it has no face although the face is there. In the app, every loss empties the 20 s buffer (`camera.js:483`).
- **Misplaced:** the tracker says `tracking`, but the center of a region is more than half that region's height away from the true skin patch, 12 px in the author's scene.
- **Light** and **dark** are the author's Fitzpatrick I–II and V–VI faces.
- **Right** and **wrong** readings are within 5 BPM and over 10 BPM off. Without a pulse, every reading is wrong. Shares are of all seconds in which a reading could be shown.

## Why I expect trouble, from the code alone

1. **The benchmark sends perfect boxes.** `synthetic_face_bench.mjs:518` passes the ground truth. The app passes a box made of 8 px cells from a skin detector, which jumps.
2. **The benchmark scores a shape the app never reads.** G3 compares rotated polygons (`:435`). The app averages `rois`, the upright rectangles around them (`klt_tracker.mjs:236–239`). At the benchmark's own 12° tilt, the forehead rectangle holds 50% more pixels than the forehead polygon.
3. **The logarithm evens out contrast, not noise.** One grey level of noise counts 2.9 times as much on dark skin as on light. The match threshold is the same for both (`:271`). G4 tested one noise level, 1.2.
4. **Losing the face has no brake.** After a loss the app locks on again with the next frame. If the skin offers enough corners to start but not enough to hold, it loops: lock, lose, empty the buffer. Today's tracker has no such state.
5. **One line mixes new and old position.** `:280` updates `p.cx` and then uses the new value for `p.cy`. Every tilt with a sideways move pushes the regions down, whichever way it goes. In the benchmark's motion that is 0.3 to 0.6 px per second.
6. **Nothing corrects a wrong tilt angle.** The app sends boxes without landmarks, and `:296–300` then adjusts position and size only.
7. **The size correction expects a box no detector draws.** `:298` assumes that the box grows like a rotated rectangle. At 12° that is 133 px for the benchmark's face. A box drawn around the face oval has 101 px.
8. **No limit on tracking without a box.** The brief this work is based on allows 0.5 s (`c92813e` §4.3). Here it is unlimited.
9. **Corrections jump.** `:297` applies 35% in a single frame, three times a second. The brief asks for 3 to 5 frames (§5.3).
10. **The color guard compares raw color with the first frame forever** (`:265`, `:287`). It depends on brightness, so it is about three times as strict on light skin.
11. **The swap test is an easy one.** Every seat swap goes from a light to a dark face. Two people of the same skin tone were never tested.
12. **"0 drift frames" cannot fail.** After a loss the benchmark sends no box, and without a box the code cannot return to `tracking` (`:249`).
13. **G3 to G5 gate medians of 3-second clips.** Nearly half of the frames could be anywhere.
14. **The face is large.** 109 px of 320 is what a C920e shows of a 150 mm wide face at 31 to 42 cm ([70.42° by 43.3°](https://hub.sync.logitech.com/c920e/post/specifications---c920e-business-webcam-TKnike7FetCzuAt), full width or 4:3 crop). At 60 cm the same face is 57 to 76 px wide.

## Limits and verdict rule

**Hard**

| Limit | Where | At most |
|---|---|---|
| **Place** | Families 1 to 6 and 9 to 14 | 2% of frames misplaced |
| **Skin tone** | `published`, `evening`, `soft_skin`, `desk` | Dark loses 5 points more frames than light. Median IoU 0.03 apart (the author's bar) |
| **Identity** | `swap`, `swap_lean` | No run carries one person's lock over to another |
| **Input** | Whatever the app can deliver | No exception, no NaN, no region outside the frame, no misplaced region after a resize |
| **Wrong readings** | Family 15 | 5 points more than today's tracker |
| **Readings kept** | Family 15, where today's tracker gets at least 50% | 10 points fewer right readings than today's tracker, on light and on dark skin |

**Soft**

- The author's own bars in every row: median error below 2 px, median IoU of at least 0.85.
- At most 2% of frames lost.
- At most 5% background in the pixels the app reads.
- Added swing: the region's movement adds at most 0.1% to green between 42 and 180 BPM, and no more than today's tracker adds. The pulse is 0.42% on light and 0.23% on dark skin, the middle of the ranges in `2623d60`.
- G2's speed and memory, and refusal of broken input the app cannot deliver.
- **A gain:** at least 10 points more right readings than today in one row, without a hard miss in the other skin tone.

**Clear or narrow.** In families 1 to 14, a miss is **clear** if at least 8 of 10 seeds are beyond the limit by themselves. For identity it takes 3 of 20 runs. In family 15 the 95% bootstrap interval over the runs, paired with today's tracker on the same frames, must lie beyond the limit. Every other miss is **narrow**.

- **HOLD** if a hard limit is clearly missed, or if a published number does not come back.
- **CONDITIONAL-GO** if the only misses are narrow or soft.
- **GO** if nothing is missed. For the default this includes the gain.

## Step 1: reproduction

From a clean export of `e4dd4a7`: the six tests and the benchmark, one after the other. Every number that is not a time or a memory size must be identical to `RESULTS.md`.

## Step 2: the tracker alone

Ten seeds and both skin tones per row, 10 s at 30 frames per second, a perfect box every 10 frames. Each row changes the author's scene in the way it says and in no other. "Holds" means within all limits.

### 1 · Low light and dark skin (the author's motion)

Noise is in grey levels on light and dark skin, from a sensor model with 10,000 electrons at white (well lit) down to 700.

| Row | Scene | Prediction |
|---|---|---|
| `published` | Control, the author's scene at new seeds | Holds. 0.2 to 0.35 px, IoU ≥ 0.96 |
| `evening` | Noise 1.9 and 2.2. A perfect region still reads every pulse | Light holds. Dark **fails**, 1 to 15% of frames lost |
| `dim` | Noise 2.7 and 3.3. No tone limit, because dark skin is barely readable here in any case | Dark loses ≥ 50% |
| `dark_room` | Noise 4.6 and 6.4, then a denoiser and 3-level steps (banding). No tone limit | Light loses ≤ 2%, dark ≥ 60% |
| `soft_skin` | Half the author's skin contrast | Light holds. Dark **fails**, 5 to 40% lost |
| `smooth_skin` | A quarter of it. Soft | No lock on either tone, ≥ 80% lost |

For rows 2 to 6 I also report where the anchors sit: bare skin, or brows, eyes, hair and background.

### 2 · Background

| Row | Scene | Prediction |
|---|---|---|
| `bookcase` | Hard-edged books behind the author's motion | Holds, ≤ 1% of anchors on background |
| `bookcase_wide` | Boxes 12% too wide and 6% to one side, so one cheek region touches the books. Truth moves along with the box error | Holds, but 10 to 30% of that cheek's anchors sit on the edge or the books |
| `bookcase_turn` | Head turns of 25° | Place holds. 10 to 35% of the far cheek region is books, **soft miss** |

### 3 · Faces that move by themselves (sitting still otherwise)

| Row | Scene | Prediction |
|---|---|---|
| `brows` | Brow lifts of 4 to 8 mm with wrinkles, every 2 to 5 s. Measured maximum: 2 to 8 mm, mean 6 ([11 patients](https://asaps.confex.com/asaps/2012/webprogram/Paper5367.html)) | Place holds. Brow in the forehead region during lifts |
| `blinks` | Every 1.5 to 5 s | Holds |
| `chewing` | 0.94 to 2.17 Hz (measured range, cited in `1ed2cc7`), chin drop 8 to 12 mm, so the cheek regions move 2 to 3 mm on average | Place holds. The still forehead region is moved by the cheeks, added swing 0.05 to 0.3%, **soft miss** |
| `talking` | 2 to 5 Hz, irregular, 6 mm, with brows and blinks | Place holds, added swing 0.05 to 0.2% |

### 4 · Turned heads

| Row | Scene | Prediction |
|---|---|---|
| `yaw` | ±25°, 5 s per cycle, on a rounded head with light that stays in the room | Place holds. IoU 0.75 to 0.88, **soft miss** |
| `pitch` | ±20° | The same, IoU 0.75 to 0.9 |
| `yaw_outline` | No limit. Boxes around the visible head instead of perfect ones | Misplaced in 20 to 50% of frames |

### 5 · Blur, flicker, color

| Row | Scene | Prediction |
|---|---|---|
| `blur_fast` | 33 ms exposure, the author's motion at three times the speed | Light holds. Dark loses 5 to 30% |
| `flicker_5`, `flicker_15` | Brightness drawn anew for each frame, 5% and 15% wide | Holds |
| `mains` | 100 Hz light with a rolling shutter, bands of ±10% | Holds |
| `color_step` | Red +10% and blue −10% within one frame | Light is lost once in ≥ 90% of runs, dark never |
| `warm_lamp` | The same over 20 s | As `color_step` |

### 6 · One minute (1,800 frames)

| Row | Scene | Prediction |
|---|---|---|
| `minute` | The author's motion | Holds, no growth over time |
| `minute_alone` | Soft. One box at the start, then none | **Fails**: 10 to 30 px off at the end, and still `tracking` |
| `minute_jitter` | Boxes off by 2.5% in place and 4% in size, new each time | 1.2 to 2.2 px. Added swing 0.05 to 0.3%, **soft miss** |

For all three: error per 10 s, and the part of the green trace that repeats with the boxes, 3 times a second.

### 7 · Another person (20 runs)

| Row | Scene | Prediction |
|---|---|---|
| `swap` | Another face of the same skin tone, from one frame to the next | Holds, 0 of 20 |
| `swap_lean` | B leans in front of A within 1.5 s while A moves aside. The box is A's until half of A is covered, then B's | Holds, ≤ 1 of 20 |
| `swap_lean_soft` | Soft. The same with `soft_skin` | ≤ 3 of 20 |

### 8 · Broken input

- **The app can deliver (hard):** a rotated phone (320×240 to 240×320), a new size (to 160×120 and 640×480), one frame repeated for 60 s, the smallest box of the detector on bare background, a box at the edge.
- **It cannot (soft):** boxes with NaN, infinity, zero or negative size, outside or larger than the frame, a 16×16 px face, buffers that are empty, too short or half the size, NaN in a luma frame, eyes without a box that jump to another face, eyes in one point.

I expect the hard part to hold. In the soft part, a box of zero or negative size becomes a 20×24 px "face" and is tracked where it finds texture, and eyes without a box are followed without any check.

### 9 to 14 · Shutter, glasses, hand, distance, speed, tilt

| Row | Scene | Prediction |
|---|---|---|
| `skew` | Rolling shutter with 25 ms readout, motion at three times the speed | Holds |
| `glasses_slide` | Frames slide 11 mm down in 20 s and are pushed back in 0.25 s | Holds. 5 to 15% of cheek anchors on the rims |
| `hand_cheek`, `hand_forehead` | The person's own hand, same skin, rests on one region for 2 s. The covered region does not count | Holds the author's G5 bars |
| `desk` | A face of 76 px, about 60 cm away | Light holds. Dark loses up to 10%, **may fail** |
| `desk_far` | 57 px. No tone limit | Light IoU ≥ 0.9. Dark loses 10 to 50% |
| `shake` | A "no" of ±15° at 1.5 to 2 Hz | Light holds. Dark loses 5 to 30% |
| `fps_15` | 15 frames per second, the author's motion | Holds |
| `gaps` | 10% of frames missing, and 200 ms gone every 5 s | Place holds, 2 to 10% lost |
| `tilt` | Head tilts of 12 to 16°, held 2 to 3.5 s | Holds. But 15 to 35% of the pixels the app reads lie outside the true patch |
| `tilt_oval` | The same with boxes drawn around the face oval | Place holds. The regions shrink by 10 to 18% and slide 3 to 6 px toward the brows, IoU 0.55 to 0.75, **soft miss** |

## Step 3: the whole app (family 15)

The real `startCamera()` with its files unchanged, fed with my frames. Twelve seeds and both skin tones per row, 30 s, so up to 11 readings per run. Four arms see the same frames:

1. **`today`**, the app without the flag
2. **`klt`**, the app with `?klt=1`
3. **`klt_ideal`**, the same with perfect boxes
4. **`true`**, a perfect region

The hairline is drawn as skin, so that the skin detector returns the same box for both tones. Noise is the 10,000-electron level (1.2 and 1.4) unless the row says otherwise. `today` gives 100% right readings on both tones in 9 of the first 11 rows, 79% for dark in `turning` and 88% for dark in `desk_far` (3 rehearsal seeds, 4 for `evening`).

| Row | Right readings with `klt`, light | Dark |
|---|---:|---:|
| `sitting` | ≥ 95% | ≥ 85% |
| `moving` (the author's motion) | ≥ 90% | 70 to 100% |
| `tilting`, `chewing`, `nodding` (a beat of 1.1 to 2 Hz) | ≥ 85% | 60 to 100% |
| `turning` (20 to 25°), `calling` (talking, brows, blinks, small turns) | ≥ 80% | 40 to 95% |
| `evening` (noise 1.9 and 2.2) | ≥ 95% | **Fails**, ≤ 40% |
| `soft_skin` | ≥ 80% | **Fails**, ≤ 60% |
| `desk` (76 px) | ≥ 90% | **Fails**, ≤ 80% |
| `desk_far` (57 px) | ≥ 80% | **Fails**, ≤ 50% |
| `smooth_skin` | Same as today, because KLT never starts | 20 to 100% |
| `bookcase` (today: 0%) | ≤ 15% | ≤ 15% |
| `warm_lamp` (today: 12% and 42%) | ≤ 15% | ≤ 45% |

- **Without a pulse:** `sitting`, `moving`, `tilting`, `turning`, `chewing`, `calling` and `nodding` again. I expect no arm to show a reading. These runs also give the added swing of each arm. I expect `klt` to be steadier than `today` in `sitting` and `moving`, which would be a real point in its favor.
- **Weak pulse:** `moving`, `turning` and `calling` with 1/8 of the pulse on light and 1/2 on dark skin. Here `today` reaches 36 to 73%, so there is room for a gain. I expect `klt` to gain at least 10 points in one of them on light skin.

**Family 16 · Speed and memory.** CPU time per frame for the author's face and for one that fills the frame, at both sizes, and peak memory. I expect G2 to hold.

## Step 4: reported without limits

1. **How strong is the texture of real skin?** The author's contrast is an assumption, and half of my findings may depend on it. I take the first ten portraits from a public-domain NASA image search that show one face from the front, scale them to 109 px and measure the skin contrast in the three regions like in the author's scene. Then I count the tracker's anchors and see whether it holds on the still photo with the author's noise. I keep numbers only, no picture, no name.
2. **What each suspicion is worth.** I switch off one suspected flaw at a time in a copy in memory and measure again. Suspicion 5 first: I expect the benchmark's median error to fall by at least a third.
3. **Repairs**, on separate seeds. They cannot change the verdict.

## Rules for the evidence

- Seeds 70000 to 70009 are for rehearsal, 71000 to 71011 are locked. Repairs use 72000 and up. The author's seeds end at 1504.
- The harness is committed before the first run on locked seeds. Each row runs once. A row added after seeing results is marked "added later" and cannot change the verdict.
- A scene bug found in rehearsal may be fixed, a limit may not. Wrong predictions stay in the report.
- Everything comes from `test_klt_audit.mjs`: Node's standard library, one process, one thread, below 180 MB. Runs over 5 minutes go through `qex`.
- By default a test passes when a defect shows up as reported. `KLT_AUDIT_GATE=1` demands the hard limits. `KLT_AUDIT_TARGET` and `KLT_AUDIT_WEB` point the same tests at a repaired tracker or app.
- Scratch files stay in `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/klt-roi-audit`, which I delete at the end.

**My verdict predictions:** default **HOLD** (90%), opt-in **CONDITIONAL-GO** (85%), core **HOLD** (75%). If dark skin keeps its readings in `evening`, `soft_skin` and `desk`, my main objection is wrong, and I will say so.

## Files (SHA-256)

Reviewed, at `e4dd4a7`. The wiring at `4520b40` carries the same `klt_tracker.mjs`, byte for byte.

| File | SHA-256 |
|---|---|
| `README.md` | `e541a1d457dbb9c95ec7e0b66ba7f1aef96688e65d43b9509117030df83c4f5c` |
| `RESULTS.md` | `5867d007eb575c13ad90af049ffa49822e9bf971e62297fb42f0ac01fba59a75` |
| `klt_tracker.mjs` | `365035b972ac9eb0869f46787d938f2957ea8ec5da1175965c93e75ddc752287` |
| `klt_tracker.test.mjs` | `be493550a514bf821f10c3f0624179b9d5e1b86ad877e725ce73d88ed2277476` |
| `synthetic_face_bench.mjs` | `342ec71ea15dac7705709c12112d1de9e8ad5c9399411a7a760757af93f77e32` |

Pinned for family 15:

| File | Commit | SHA-256 |
|---|---|---|
| `webapp/public/camera.js` | `4520b40` | `f9d6c65cfe88ff8afe632cbdc02b21f47c1c17228f442dcc91bdba6720c344e8` |
| `webapp/public/face_tracker.mjs` | `ff7b5dc` | `0ad65ffa1ef8a8fdb7932ad1d3c540d7c71dcec954b1fb1d6bf7b20e27500e31` |
| `webapp/public/model_runtime.mjs` | `ff7b5dc` | `33e7f3296cd5480c6c26590281811c4458e3467ea8ba45127e6960a0eefc4948` |

Briefs cited, none of them on `main`: `c92813e` (face tracking), `1ed2cc7` (talking and chewing), `2623d60` (screen light).
