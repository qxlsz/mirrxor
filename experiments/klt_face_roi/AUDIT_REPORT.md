# Audit of the 30 Hz KLT face tracker (`e4dd4a7`): hold as the default

**Do not turn KLT on by default yet.** Its published numbers are real, every one except times and memory came back exactly. But the benchmark hands the tracker perfect face boxes. The app hands it boxes from its own skin detector, and there KLT clearly misses the [locked](AUDIT_PLAN.md) limit for kept readings in 14 of 24 checks. It never showed a wrong reading.

| Use | Verdict | Why |
|---|---|---|
| **Default**, as wired in `4520b40` and now on `main` | **HOLD** | 14 clear hard misses, and no row with a gain |
| **Opt-in**, behind `?klt=1` | **CONDITIONAL-GO** | No wrong reading in 586 runs, every change of person caught, every input the app can send handled. It does lose readings |
| **Core**, fed by a landmark detector later | **HOLD**, but close | 3 of 76 hard checks missed. Two of them go away with a one-line repair, or when the detector also sends the eyes |

A reading within 5 BPM counts as **right**. Pairs such as 37 / 82 are the author's light and dark face.

1. **The tracker mistakes its own corrections for a cut.** Three times a second it moves its regions 35% of the way toward the new box. Then it compares them with its first look at the face, and a shift of 3 to 4 px is enough to fail. With boxes that are 2.5% off it lost the face 638 times in 20 minutes, with perfect boxes never. One added line brings that to zero.
2. **A turned head loses the lock, even with perfect boxes.** At 20 to 25° today's app gives 100 / 88% right readings, KLT none.
3. **A loss has no brake.** Each one empties the app's 20 s buffer, and the next frame locks on again. While somebody talks on a call, that happens 14 to 16 times in 30 s and no reading appears. Today it is 100%.
4. **The accuracy does not reach the app.** The benchmark says 0.27 px. In the app the regions sit 4 to 16 px beside the true ones, no closer than today's, because both follow the same box.
5. **No test could show this.** I fed the benchmark's own ten clips to the app. It loses the face in five of them within the same 3 s, where the benchmark reports 0 losses. The longest KLT run in the wiring's tests is 35 frames, and a reading needs 600.

**Two results speak for KLT**

- **With perfect boxes it beats what ships.** On ten real portraits it kept the app's buffer full all the time. Today's app manages 50 to 66% there, and so does KLT as wired. The tracker is worth keeping, its boxes are not.
- **My main objection was wrong.** I expected camera noise to cost dark skin its lock. With perfect boxes it does not. In evening light nothing is lost on either tone, and 99% of the anchors stay on bare skin. In the app KLT takes readings from light skin at least as often as from dark.

## What is on `main` now

While I was writing this, the unified app reached `main` (`afc40a3`), with KLT behind `?klt=1`. It drives KLT with the same lines, and it already has the repair of line 280. Everything else in this report applies to it. Four rows with the files of `afc40a3`, 4 seeds per tone, right readings in %:

| | `sitting` | `moving` | `turning` | `calling` |
|---|---:|---:|---:|---:|
| Today's app | 100 | 100 | 100 | 100 |
| KLT on `main` | 50 / 95 | 30 / 16 | 0 | 0 |
| KLT on `main` with the other five repairs | 100 | 100 | 89 / 100 | 100 |

The five repairs fit those files without changes, and all 24 changes of person still empty the buffer.

## What this means for real faces

The author's skin has a finer pattern than real skin, so the app rows look worse than life. I checked that in two ways after the locked run. Neither counts toward the verdict.

**Ten public-domain NASA portraits**, scaled to webcam size and panned by a few pixels like a swaying camera, in the unchanged app. The numbers are the share of time in which the 20 s buffer is full, so that a reading is possible.

| Face and sway | Today | KLT as wired | KLT with six repairs | KLT with perfect boxes |
|---|---:|---:|---:|---:|
| 109 px, 2 px sway | 66% | 66% (3) | 71% (0) | 100% (0) |
| 109 px, 6 px sway | 62% | 57% (5) | 54% (0) | 100% (0) |
| 76 px, 4 px sway | 50% | 51% (4) | 51% (0) | 100% (0) |

In brackets: portraits on which KLT lost the face at least once in the minute.

The repairs end the losses. They do not fill the buffer more often, because the jumping boxes also trip the app's own guard against color steps. Only better boxes do that.

These portraits have more skin contrast than the author's face, not less: 8% (1.8 to 13.5) against 3.3%. I had suspected the opposite. They carry 11 to 31 anchors. A shift of about 6 px makes them fail the comparison with the first look, on the author's face 3 to 4 px do.

**The author's face with the portraits' match curve.** Right readings in %, 8 seeds per tone. The last two rows use 6 fresh seeds:

| | `sitting` | `moving` | `tilting` | `chewing` | `nodding` | `turning` | `calling` | `desk` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Today | 84 / 100 | 88 / 75 | 85 / 100 | 75 / 90 | 84 / 98 | 25 / 38 | 42 / 90 | 88 / 100 |
| KLT | 88 / 100 | 88 / 100 | 63 / 83 | 88 / 100 | 88 / 100 | 0 | 33 | 88 / 76 |
| KLT, perfect boxes | 100 | 84 / 100 | 100 | 100 | 100 | 41 / 25 | 100 | 100 |
| Today, fresh seeds | 67 / 100 | 50 / 91 | 50 / 100 | 67 / 100 | 67 / 100 | 0 / 39 | 8 / 97 | 76 / 100 |
| KLT with six repairs, fresh seeds | 67 / 100 | 67 / 100 | 67 / 100 | 67 / 100 | 67 / 100 | 0 / 36 | 65 / 100 | 83 / 100 |

Here KLT as wired ties with today's app or does slightly better while sitting, moving, chewing and nodding. It loses on turned heads, on dark skin while talking and at desk distance, and somewhat with tilted heads. With perfect boxes it wins or ties everywhere except on turned heads with dark skin. So the turned head is a real weakness, and the boxes decide the rest. With the six repairs KLT ties or wins in every cell, the worst is 3 points down.

## What holds

- **With perfect boxes the tracker is sturdy.** Books behind the head, evening light, brightness flicker, blur, a rolling shutter, sliding glasses, a hand on the face, 15 frames per second and a face of 57 px never put a region in the wrong place. That limit is coarse, 12 px. It also passes when I take out the outlier rejection. The pixel columns below say more.
- **Anchors stay on skin.** In `published`, `evening`, `dim` and behind books 98 to 100% of them sit on bare skin, on both tones. Only on light skin with a quarter of the author's contrast do most of them move, to the hairline and the edge of the face.
- **Brows, blinks, chewing and talking** move the regions by 0.2 to 0.7 px. That adds 0.10 to 0.23% false swing to green, against a pulse of 0.42 / 0.23%.
- **No 3 Hz trace with perfect boxes.** The part of the green trace that repeats with the boxes is 0.05 / 0.03%. With boxes that are 2.5% off it is 0.52 / 0.08%.
- **Nobody slips in.** All 60 changes of person were caught, sudden or within 1.5 s, on the same skin tone. In the app KLT empties the buffer in 60 of 60 cases and today's app in 40, because it misses all 20 sudden ones.
- **Regions are often steadier than today's.** Without a pulse they add 0.14% false swing while sitting, today's 0.23 / 0.19%. Only the author's own motion on light skin is worse, 0.50 against 0.43%.
- **Fast and small.** 1.1 ms per frame, 1.5 ms when the face fills the picture, p95 below 3 ms.

## From HOLD to GO

I tried six small repairs on seeds the audit had not used. Four change the tracker, two the app. They are text patches in `REPAIRS` and `APP_REPAIRS` of [`test_klt_audit.mjs`](test_klt_audit.mjs).

| Repair | Where | Before | After |
|---|---|---|---|
| `look`: take a new first look, pattern and color, after a box has moved the regions | tracker, after `:306` | Boxes 2.5% off: 350 losses in 10 minutes, 7 / 10% misplaced | 0 losses, 0% misplaced |
| `order`: compute y from the old x | `:280` | Author's benchmark: 0.273 / 0.297 px | 0.074 / 0.205 px |
| `size`: correct the size only while the head is upright | `:299` | Tilted head, boxes around the oval: 5.1 / 5.2 px, IoU 0.56 / 0.55 | 2.0 / 2.2 px, IoU 0.82 / 0.80 |
| `rects`: give the app upright boxes of the region's true size | `:236` | Author's motion: 0.95 / 0.30% false swing | 0.09 / 0.10% |
| `fallback`: if the look changes slowly and the detector still sees the same face, go on with today's regions and keep the buffer | `camera.js:130` | Turned heads in the app, first four repairs: 52 / 15% right | 86 / 94% |
| `brake`: after 3 losses in 10 s leave the face to today's tracker for 30 s | `camera.js:29` | Smooth skin in the app, first four repairs: 100 / 0% right | 100 / 77% |

**All six together in the app**, 6 seeds per tone. Right readings in %, today and repaired:

| Row | Today | KLT with six repairs | KLT as reviewed, locked seeds |
|---|---:|---:|---:|
| `sitting` | 100 | 100 | 37 / 82 |
| `moving` | 100 | 100 | 23 / 45 |
| `tilting` | 100 | 100 | 8 / 31 |
| `chewing` | 100 | 100 | 24 / 96 |
| `nodding` | 100 | 100 | 46 / 73 |
| `turning` | 100 | 86 / 94 | 0 |
| `calling` | 100 | 100 | 0 |
| `evening` | 100 | 100 | 37 / 73 |
| `soft_skin` | 100 | 100 | 93 / 100 |
| `desk` | 100 | 100 | 92 / 47 |
| `desk_far` | 100 / 56 | 100 / 50 | 100 / 72 |
| `smooth_skin` | 100 | 100 / 77 | 100 / 0 |
| `bookcase` | 0 | 0 | 0 |
| `warm_lamp` | 0 / 29 | 2 / 41 | 2 / 23 |

22 of 24 kept-readings checks hold, as reviewed it was 6 of 24. Two are left. On smooth dark skin the brake needs three losses before it helps. And with turned heads one of six light runs lost its buffer, because the switch to today's regions looked like a color step to the app. No run shows a wrong reading, and all 60 changes of person still empty the buffer.

**With a weak pulse the result is mixed.** While moving, the repaired KLT gives 79 / 76% right readings and today's app 53 / 39%. It stays behind on a call, 79 / 33% against 82 / 55%, and with turned heads, 53 / 38% against 62 / 58%. With six seeds only the gain on dark skin is beyond chance.

I designed these after seeing the failures, on my own scenes. They are a starting point for a new plan, not a validated fix. Loosening the appearance check or switching it off did not help: turned heads still failed, and more regions ended up in the wrong place.

**The opt-in can stay as it is.** It fails safely. But nobody should judge KLT by it yet, because as wired it mostly shows how the skin detector jumps.

**Build, in this order**

1. **Merge the repairs.** `order` is already on `main`, the other five fit there as they are. The three in the tracker add 347 bytes. The file sits just below the 20,000 bytes that its own tests allow, so that limit has to move first.
2. **Send the eyes with the box.** The tracker already accepts them (`:140`, `:302`), the app never sends them. With eyes that are 1.2% of the face width off, the same noisy boxes cost 0.5 losses per minute instead of 32, and 0.9 px instead of 4.8 / 4.5. Eyes are also the only cure for a lock on a tilted head.
3. **Replace the skin boxes by a small landmark detector**, as `c92813e` planned. This is where the gain is: with perfect boxes KLT held all ten portraits all the time.
4. **Give the benchmark real conditions:** the app's own boxes, a head that is tilted at the start, clips of a minute, two people of the same skin tone, and one test in which a reading must appear with KLT on.

**GO as the default needs all of these**

- `KLT_AUDIT_GATE=1` passes on the locked seeds and on a fresh block. It demands every hard limit of the plan. Today 13 of its 60 tests fail. In a short pass with one seed per row, the four tracker repairs leave two, `turning` and `smooth_skin`. Those need the app patches.
- At least one row gains 10 points over today's app. The repaired version does that while moving with a weak pulse, on fresh seeds.
- A replay of consented webcam video agrees, on light and dark skin. Drawn faces and studio portraits cannot settle that.

## Findings

Line numbers belong to `klt_tracker.mjs` at `e4dd4a7` and `camera.js` at `4520b40`.

| | Finding | Where | Evidence |
|---|---|---|---|
| **High** | After a box moves the regions, they are compared with a first look taken somewhere else on the skin. Anchors in zones that no longer match are dropped, then the face | `klt_tracker.mjs:285–290`, `:297` | `minute_jitter`: 15% of frames lost, 10% misplaced. App: 12 of the 14 clear misses are in rows without large turns |
| **High** | Turned heads look too different from the first look. About ten anchors on one cheek are left | `:285–290` | `yaw`: 10 / 14% of frames lost with perfect boxes. App: 0% right readings |
| **High** | A loss empties the buffer, and the next frame locks again. Nothing counts losses or returns to today's tracker | `camera.js:132`, `:155–165` | `calling`: 0% against 100%. `smooth_skin` on dark skin: 58 losses in 30 s |
| **High** | The benchmark cannot see any of this | `synthetic_face_bench.mjs:518`, `:415` | Its ten clips: 0 losses there, 5 clips with a loss in the app. Played on for 30 s: 23 losses |
| Medium | A lock on a tilted head assumes that it is upright, and nothing corrects that later | `klt_tracker.mjs:257` | `relock_tilted`: one black frame at 12 to 16° tilt, then 10 px off and 28 / 29% misplaced for as long as the head stays tilted |
| Medium | The app never sends the eyes that would correct tilt, size and place | `camera.js:80`, `:104`, `:163` | `jitter_eyes` |
| Medium | G3 scores rotated polygons. The app reads the upright rectangles around them, which grow with every tilt | `klt_tracker.mjs:236–239`, bench `:435` | 23% of the pixels read lie outside the true region. The author's motion adds 0.98 / 0.31% false swing |
| Medium | y is computed from the new x, so every tilt with a sideways move pushes the regions the same way | `klt_tracker.mjs:280` | The author's own benchmark falls from 0.273 to **0.074 px** with this line fixed. Already fixed on `main` |
| Medium | That bug adds the same error to both faces and hides part of the skin-tone gap | G4 in `RESULTS.md` | With the line fixed the gap is 0.0128, not 0.0034. As reviewed it is 0.043 over a minute and 0.047 at half the skin contrast |
| Medium | Size is corrected as if a tilted box grew like a rotated rectangle | `:298` | `tilt_oval`: regions 17% too small, forehead and cheeks 5 px off |
| Medium | Light bands from 100 Hz lamps and a rolling shutter break the lock | `:271`, `:288` | `mains`, bands of ±10%: 28 / 36% of frames lost |
| Medium | The color guard compares raw color with the first frame forever | `:265`, `:287` | `warm_lamp`: lost in 10 of 10 runs on light skin, 0 of 10 on dark |
| Low | No limit on tracking without a box. The brief allows 0.5 s | `camera.js:80` | After a minute 2.6 / 4.1 px off. I had expected 10 to 30 |
| Low | Accepted without complaint: a box larger than the frame, NaN pixels in a luma frame, eyes without a box that jump to another place | `:256`, `:174`, `:302` | Family 8. The app sends none of these |
| Low | Frames wider than 640 px with a large face lose the right cheek, because the crop is cut at 320 samples | `:165` | 1280×960, face of 653 px: 46% of frames lost |
| Low | "0 drift frames" cannot fail, and G3 to G5 gate medians only | `:249`, bench `:625` | From reading |

## Results

Ten seeds and two skin tones per row unless stated. Pairs are light / dark, a single number means both are equal. **MISS** is a clear miss of a hard limit.

### The tracker alone, with perfect boxes unless the row changes them

"Outside" is the share of the pixels the app would read that lie beside the true regions. "Added swing" is the false movement in green between 42 and 180 BPM that a perfect region would not have. A dash means that the tracker never held for 5 s. "Hold" refers to the hard limits of the [plan](AUDIT_PLAN.md#limits-and-verdict-rule), in most rows only the place.

| Row | Lost % | Misplaced % | Forehead px | Cheeks px | IoU | Background % | Outside % | Added swing % | Hard limits |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Light and skin** | | | | | | | | | |
| `published` | 0.0 | 0.0 | 0.28 / 0.47 | 0.32 / 0.38 | 0.971 / 0.960 | 0.0 | 23 | 0.98 / 0.31 | hold |
| `evening` | 0.0 | 0.0 | 0.28 / 0.59 | 0.31 / 0.44 | 0.972 / 0.954 | 0.0 | 23 | 0.98 / 0.28 | hold |
| `dim` | 0.0 | 0.0 | 0.31 / 0.82 | 0.32 / 0.76 | 0.970 / 0.927 | 0.0 | 23 / 24 | 0.98 / 0.30 | hold |
| `dark_room` | 0.0 / 27.3 | 0.0 / 0.7 | 0.49 / 5.08 | 0.34 / 5.42 | 0.962 / 0.625 | 0.0 / 1.1 | 22 / 37 | 0.91 / – | hold |
| `soft_skin` | 0.0 | 0.0 | 0.39 / 0.89 | 0.34 / 0.89 | 0.966 / 0.919 | 0.0 | 23 / 24 | 0.97 / 0.32 | **skin tone, IoU: MISS** |
| `smooth_skin` | 79.2 / 34.7 | 2.7 / 0.2 | 8.04 / 7.82 | 7.63 / 7.36 | 0.509 / 0.527 | 2.3 / 2.0 | 47 / 44 | – | place, light: narrow miss (soft) |
| **Background** | | | | | | | | | |
| `bookcase` | 0.0 | 0.0 | 0.28 / 0.50 | 0.31 / 0.40 | 0.972 / 0.958 | 0.0 | 23 | 0.97 / 0.31 | hold |
| `bookcase_wide` | 0.0 | 0.0 | 0.39 / 0.60 | 0.40 / 0.51 | 0.963 / 0.950 | 2.4 / 2.1 | 24 | 1.29 / 1.48 | hold |
| `bookcase_turn` | 10.0 / 16.5 | 0.0 | 1.82 / 1.77 | 0.97 / 0.93 | 0.801 / 0.818 | 2.2 / 2.0 | 12 | – | hold |
| **Faces that move by themselves** | | | | | | | | | |
| `brows` | 0.0 | 0.0 | 0.65 / 0.45 | 0.50 / 0.33 | 0.945 / 0.964 | 0.0 | 7 / 6 | 0.22 / 0.11 | hold |
| `blinks` | 0.0 | 0.0 | 0.16 / 0.31 | 0.16 / 0.31 | 0.984 / 0.971 | 0.0 | 5 | 0.10 / 0.12 | hold |
| `chewing` | 0.0 | 0.0 | 0.50 / 0.45 | 0.66 / 0.67 | 0.941 / 0.943 | 0.0 | 7 | 0.18 / 0.19 | hold |
| `talking` | 0.0 | 0.0 | 0.76 / 0.59 | 0.67 / 0.56 | 0.929 / 0.945 | 0.0 | 8 / 7 | 0.23 / 0.12 | hold |
| **Turned heads** | | | | | | | | | |
| `yaw` | 10.4 / 14.1 | 0.0 | 1.84 / 1.74 | 0.97 / 0.91 | 0.798 / 0.824 | 2.1 / 1.9 | 12 | – | hold |
| `pitch` | 2.3 / 2.2 | 0.0 | 1.87 / 2.05 | 0.87 / 0.97 | 0.827 / 0.818 | 1.2 / 1.1 | 13 | 0.31 / 0.13 | hold |
| `yaw_outline` | 18.4 / 19.9 | 68.5 / 67.9 | 14.86 / 15.18 | 16.46 / 17.05 | 0.398 / 0.395 | 0.0 | 40 / 41 | – | none |
| **Blur, flicker, color** | | | | | | | | | |
| `blur_fast` | 0.0 / 1.2 | 0.0 | 1.95 / 2.13 | 1.91 / 1.82 | 0.839 / 0.830 | 0.1 / 0.2 | 25 | 1.09 / 0.60 | hold |
| `flicker_5` | 0.0 | 0.0 | 0.30 / 0.49 | 0.32 / 0.38 | 0.970 / 0.960 | 0.0 | 23 | 0.98 / 0.31 | hold |
| `flicker_15` | 0.0 | 0.0 | 0.29 / 0.50 | 0.31 / 0.35 | 0.972 / 0.961 | 0.0 | 23 | 0.99 / 0.31 | hold |
| `mains` | 28.4 / 35.5 | 0.1 / 0.0 | 7.88 / 7.95 | 7.49 / 7.60 | 0.514 / 0.511 | 2.2 | 45 / 44 | – | hold |
| `color_step` | 6.9 / 0.0 | 0.0 | 0.54 / 0.47 | 0.59 / 0.38 | 0.948 / 0.959 | 0.6 / 0.0 | 32 / 23 | – / 0.31 | hold |
| `warm_lamp` | 2.1 / 0.0 | 0.0 | 0.37 / 0.57 | 0.33 / 0.63 | 0.968 / 0.941 | 0.2 / 0.0 | 27 / 22 | 0.95 / 0.26 | hold |
| **One minute** | | | | | | | | | |
| `minute` | 0.0 | 0.0 | 0.37 / 0.79 | 0.30 / 0.71 | 0.970 / 0.927 | 0.0 | 23 / 22 | 0.95 / 0.25 | hold |
| `minute_alone` | 0.0 | 0.0 | 2.52 / 2.81 | 2.57 / 2.88 | 0.792 / 0.756 | 0.0 | 26 / 24 | 0.95 / 0.36 | hold |
| `minute_jitter` | 14.1 / 15.1 | 9.6 / 10.5 | 5.30 / 4.97 | 4.59 / 4.35 | 0.649 / 0.659 | 1.7 / 1.6 | 39 / 38 | 0.78 / 0.56 | **place, light: MISS**; **place, dark: MISS** |
| **Rolling shutter** | | | | | | | | | |
| `skew` | 1.1 / 3.2 | 0.0 | 2.08 / 2.11 | 1.93 / 1.91 | 0.830 / 0.827 | 0.2 / 0.4 | 26 / 28 | 1.13 / 0.49 | hold |
| **Glasses** | | | | | | | | | |
| `glasses_slide` | 0.7 / 0.5 | 0.0 | 0.23 / 0.55 | 0.22 / 0.49 | 0.978 / 0.953 | 0.0 | 5 | 0.10 / 0.15 | hold |
| **Own hand** | | | | | | | | | |
| `hand_cheek` | 0.0 | 0.0 | 0.21 / 0.37 | 0.20 / 0.34 | 0.981 / 0.967 | 0.0 | 5 | 0.10 / 0.12 | hold |
| `hand_forehead` | 0.0 | 0.0 | 0.21 / 0.36 | 0.20 / 0.37 | 0.980 / 0.963 | 0.0 | 5 | 0.09 / 0.13 | hold |
| **Distance** | | | | | | | | | |
| `desk` | 0.0 | 0.0 | 0.25 / 0.49 | 0.21 / 0.35 | 0.970 / 0.946 | 0.0 | 23 | 1.01 / 0.32 | hold |
| `desk_far` | 0.0 | 0.0 | 0.24 / 0.41 | 0.24 / 0.30 | 0.957 / 0.938 | 0.0 | 25 / 23 | 1.11 / 0.35 | hold |
| **Speed and gaps** | | | | | | | | | |
| `shake` | 10.8 / 13.8 | 0.0 | 2.09 / 1.94 | 1.42 / 1.17 | 0.830 / 0.848 | 0.6 / 0.7 | 11 / 9 | 0.45 / 0.31 | hold |
| `fps_15` | 0.0 | 0.0 | 0.51 / 0.76 | 0.51 / 0.52 | 0.954 / 0.943 | 0.0 | 23 / 22 | 0.92 / 0.38 | hold |
| `gaps` | 0.6 / 1.2 | 0.0 | 0.40 / 0.55 | 0.45 | 0.960 / 0.954 | 0.1 / 0.2 | 25 | 0.93 / 0.33 | hold |
| **Tilted heads** | | | | | | | | | |
| `tilt` | 0.0 | 0.0 | 0.18 / 0.41 | 0.24 / 0.33 | 0.979 / 0.965 | 0.1 | 27 / 26 | 0.46 / 0.24 | hold |
| `tilt_oval` | 0.0 | 0.0 | 5.12 / 5.23 | 4.96 / 5.03 | 0.565 / 0.559 | 0.0 | 22 | 0.40 / 0.38 | hold |

**Soft limits.** The author's own accuracy bars (below 2 px, IoU of at least 0.85) are missed in 13 of 36 rows: `dark_room`, `smooth_skin`, `bookcase_turn`, `yaw`, `pitch`, `yaw_outline`, `blur_fast`, `mains`, `minute_alone`, `minute_jitter`, `skew`, `shake`, `tilt_oval`. More than 2% of the frames are lost in 12: `dark_room`, `smooth_skin`, `bookcase_turn`, `yaw`, `pitch`, `yaw_outline`, `mains`, `color_step`, `warm_lamp`, `minute_jitter`, `skew`, `shake`. Background never passes 5% of the pixels. The added swing is above 0.1% in 56 of the 60 cells that have one.

**One minute.** Median error per 10 s:

| Row | 0–10 s | 10–20 s | 20–30 s | 30–40 s | 40–50 s | 50–60 s | In step with the boxes |
|---|---:|---:|---:|---:|---:|---:|---:|
| `minute` | 0.3 / 0.4 | 0.2 / 0.6 | 0.4 / 0.8 | 0.3 / 0.8 | 0.4 / 0.8 | 0.4 / 0.9 | 0.05 / 0.03% |
| `minute_alone` | 2.1 / 1.9 | 3.1 / 3.0 | 1.4 / 1.9 | 3.2 / 3.5 | 2.4 / 3.2 | 2.6 / 4.1 | 0.05 / 0.05% |
| `minute_jitter` | 3.9 / 4.5 | 5.2 / 5.5 | 5.2 / 4.9 | 4.5 / 3.7 | 4.7 / 4.5 | 5.7 / 4.3 | 0.52 / 0.08% |

**Another person.** `swap`, `swap_lean` and `swap_lean_soft`: 0 of 20 runs carried over in each.

**Added later**, 5 seeds. `jitter_05` to `jitter_20` are `minute_jitter` with boxes 0.5 to 2% off, `jitter_eyes` sends eyes along with the 2.5% boxes, `relock_tilted` shows one black frame while the head is tilted. Losses per minute: 0 at 0.5%, 0 at 1%, 6.2 at 1.5%, 21 at 2% and 32 at 2.5%.

| Row | Lost % | Misplaced % | Forehead px | Cheeks px | IoU | Background % | Outside % | Added swing % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `jitter_05` | 0.0 | 0.0 | 0.57 / 0.80 | 0.55 / 0.74 | 0.947 / 0.930 | 0.0 | 23 | 0.90 / 0.25 |
| `jitter_10` | 0.0 | 0.0 | 0.99 / 1.24 | 0.90 / 1.04 | 0.916 / 0.901 | 0.0 | 24 | 0.99 / 0.29 |
| `jitter_15` | 2.0 / 3.1 | 0.5 / 1.1 | 1.70 / 2.00 | 1.46 / 1.77 | 0.867 / 0.841 | 0.3 / 0.4 | 28 / 29 | 0.98 / 0.35 |
| `jitter_20` | 8.9 / 9.9 | 4.0 / 5.3 | 3.76 / 4.78 | 3.23 / 3.93 | 0.730 / 0.684 | 1.0 / 1.2 | 34 / 37 | 0.78 / 0.55 |
| `jitter_eyes` | 0.1 / 0.3 | 0.0 | 0.89 / 0.92 | 0.96 / 0.97 | 0.866 / 0.864 | 0.0 | 27 | 0.29 / 0.23 |
| `relock_tilted` | 3.3 | 28.3 / 28.9 | 10.90 / 10.72 | 10.13 / 9.87 | 0.433 / 0.440 | 3.3 / 3.1 | 50 | 0.28 / 0.13 |

### The whole app

30 s through the real `startCamera()`, 12 seeds per tone. Right readings in %, light / dark. The change compares KLT with today's app on the same frames, with its 95% interval.

| Row | Today | KLT | KLT, perfect boxes | Losses in 30 s | Change | Kept readings |
|---|---:|---:|---:|---:|---:|---|
| `sitting` | 100 | 37 / 82 | 100 | 3.7 / 0.5 | -63 (-87 to -38) / -18 (-43 to 0) | **MISS** / narrow miss |
| `moving` | 100 | 23 / 45 | 87 / 100 | 6.5 / 5.7 | -77 (-94 to -58) / -55 (-80 to -30) | **MISS** / **MISS** |
| `tilting` | 100 | 8 / 31 | 100 | 8.3 / 5.0 | -92 (-100 to -83) / -69 (-92 to -44) | **MISS** / **MISS** |
| `chewing` | 100 | 24 / 96 | 100 | 4.2 / 0.2 | -76 (-96 to -52) / -4 (-9 to 0) | **MISS** / holds |
| `nodding` | 100 | 46 / 73 | 100 | 2.8 / 1.1 | -54 (-83 to -25) / -27 (-51 to -7) | **MISS** / narrow miss |
| `turning` | 100 / 88 | 0 | 13 / 0 | 16.7 / 19.2 | -100 (-100 to -100) / -88 (-100 to -69) | **MISS** / **MISS** |
| `calling` | 100 | 0 | 92 | 14.3 / 16.4 | -100 (-100 to -100) / -100 (-100 to -100) | **MISS** / **MISS** |
| `evening` | 100 / 99 | 37 / 73 | 100 | 3.6 / 0.8 | -63 (-87 to -38) / -26 (-51 to -2) | **MISS** / narrow miss |
| `soft_skin` | 100 | 93 / 100 | 100 | 0.3 / 0.0 | -7 (-14 to -2) / 0 (0 to 0) | holds / holds |
| `desk` | 100 | 92 / 47 | 100 | 0.1 / 2.4 | -8 (-25 to 0) / -53 (-78 to -25) | holds / **MISS** |
| `desk_far` | 100 / 87 | 100 / 72 | 100 / 92 | 0.0 / 0.5 | 0 (0 to 0) / -15 (-34 to -2) | holds / narrow miss |
| `smooth_skin` | 100 | 100 / 0 | 100 / 0 | 0.0 / 58.1 | 0 (0 to 0) / -100 (-100 to -100) | holds / **MISS** |
| `bookcase` | 0 | 0 | 100 | 33.8 / 30.8 | 0 (0 to 0) / 0 (0 to 0) | no limit / no limit |
| `warm_lamp` | 5 / 29 | 2 / 23 | 14 / 100 | 13.0 / 11.3 | -4 (-8 to 0) / -6 (-14 to 1) | no limit / no limit |

- **Wrong readings:** none, in any arm of any row. That hard limit holds everywhere.
- **A perfect region** reads 100% in every row except `desk_far` (100 / 95) and `warm_lamp` (20 / 100).
- **`bookcase`:** a quarter of the books have the color of wood, and the skin detector takes them for skin. Today's app fails there, and KLT follows it.

**Without a pulse**, 7 rows. No arm showed a reading in 168 runs each. Added swing in %:

| Row | Today | KLT | KLT, perfect boxes |
|---|---:|---:|---:|
| `sitting` | 0.23 / 0.19 | 0.14 | 0.08 / 0.13 |
| `moving` | 0.43 / 0.41 | 0.50 / 0.37 | 0.47 / 0.22 |
| `tilting` | 0.43 / 0.38 | 0.36 | 0.26 / 0.20 |
| `turning` | 0.46 / 0.48 | – | 0.27 / 0.18 |
| `chewing` | 0.25 / 0.22 | 0.18 | 0.17 / 0.19 |
| `calling` | 0.62 / 0.29 | 0.50 / 0.16 | 0.24 / 0.13 |
| `nodding` | 0.35 | 0.25 / 0.21 | 0.21 / 0.15 |

**With a weak pulse**, 1/8 of its strength on light and 1/2 on dark skin. Here today's app has room to be beaten:

| Row | Today | KLT | KLT, perfect boxes | Losses in 30 s | Change |
|---|---:|---:|---:|---:|---:|
| `moving` | 48 / 26 | 2 | 36 / 9 | 7.1 / 5.7 | -47 (-68 to -27) / -23 (-42 to -8) |
| `turning` | 51 / 45 | 0 | 7 / 0 | 16.8 / 19.3 | -51 (-70 to -31) / -45 (-64 to -26) |
| `calling` | 48 / 47 | 0 | 5 / 91 | 14.3 / 16.2 | -48 (-71 to -25) / -47 (-67 to -28) |

### Broken input, speed and memory

- **What the app can send:** 7 of 7 safe. A rotated phone and two other new sizes end in a clean loss on the first frame, 60 s of the same picture stay in place.
- **What it cannot send:** 15 of 18 refused or harmless.
- **Speed**, median and p95 in ms on a busy machine: 1.12 and 2.54 at 320×240, 1.12 and 2.44 at 640×480, 1.51 and 2.87 when the face fills 320×240.

## Predictions, scored

All three verdicts came out as predicted. The reasons did not.

- **Too harsh on the tracker:** I expected losses on dark skin in evening light, in dim light, at half contrast and far from the camera. There were none. The dark room cost 27% of the frames, not 60%. A minute without a box ends 3 to 4 px off, not 10 to 30. Boxes of zero size are refused.
- **Too kind:** I expected noisy boxes to cost 1 to 2 px and no losses. They cost about 4.7 px and 638 losses. Mains light was supposed to hold. In the app I expected at least 80 to 95% right readings on light skin, and 8 of 12 rows gave 0 to 46%.
- **No gain:** with a weak pulse I expected KLT to win at least 10 points somewhere. It won nowhere.
- 26 of the 39 rows for the tracker alone behaved as predicted. Of 28 ranges for right readings in the app 11 were right.
- Line 280 is worth more than I thought. I expected a third less error, it is 73% less on light and 31% less on dark skin.

## Limits and deviations

- **Nobody sat in front of a camera.** The faces are drawn, the portraits only panned. This audit shows what KLT can do wrong, not how often it happens at a desk.
- **Assumed, not measured:** the noise of a webcam, box noise of 2.5%, eye noise of 1.2%, a chin drop of 8 to 12 mm, a shutter of 25 ms, light bands of ±10%.
- **The app rows are drawn on the author's skin.** It is finer than real skin, see [above](#what-this-means-for-real-faces). Its hairline is drawn as skin, which helps the skin detector.
- **Memory.** The frozen harness took up to 1.3 GB in the app rows and 286 MB in the tracker rows, not the 180 MB I had promised. The final file releases what it no longer needs: 106 MB for the test suite, below 180 MB in every command. It gives the locked numbers in 39 of 39 rows for the tracker alone and in 48 of 48 app runs that I repeated.
- **Two scenes were repaired in rehearsal**, before the harness was frozen. The hand no longer wipes across both cheeks on its way to the forehead, and one input check blamed the tracker for a box that I had moved.
- **Fewer seeds after the locked run**, because the machine was busy. The tables say how many. Times are upper bounds for the same reason, the load was 60 to 100 on 18 cores.
- The benchmark's own frames in the app, the portraits, the portrait-like skin and family 17 were added later and have no say in the verdict.

## Reproduction

- **Published numbers:** 6 of 6 tests pass from a clean export of `e4dd4a7`. Every number that is not a time or a memory size is identical. Here the median at 320×240 was 1.05 ms (published 1.27) and the benchmark took 121 MB (published 117).
- **Reviewed files:** all five SHA-256 sums match the [plan](AUDIT_PLAN.md#files-sha-256). `git diff e4dd4a7` over its own files is empty.
- **Order:** plan `5ecba1e`, frozen harness `4bdeaef`, locked run. Tests, repairs and later rows came with `d2df938`, the memory fix with this report.
- **My harness** draws the author's scene value for value and repeats the published 0.273 px, 0.565 px and 0.9742 on the author's seeds. Its color rule gives the app's own reading.
- **Can the rows fail?** With all guards removed from the tracker, both swap rows miss. With only the appearance check removed they still hold, the anchors alone notice another person.
- **Seeds:** 70000 to 70009 rehearsal, 71000 to 71011 locked, 72000 and up for repairs.
- **Portraits:** the first ten hits of NASA's image search for "astronaut official portrait", all of one person seen from the front. Apple Vision located eyes and mouth. I kept numbers only.
- **Another version of the app:** `KLT_AUDIT_WEB=<folder>/webapp/public` runs the app rows on it. That is how the rows for `main` were made.

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/klt-roi-audit && mkdir -p $TMPDIR
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
A=experiments/klt_face_roi/test_klt_audit.mjs
node --test --test-concurrency=1 $A                     # 12 tests, under 2 minutes, passes while the defects are as reported
KLT_AUDIT_GATE=1 node --test --test-concurrency=1 $A    # demands every hard limit, takes about an hour, so run it through qex
node $A alone all; node $A app pulse; node $A app empty; node $A app weak          # the locked tables and the later tracker rows
node $A app portrait; node $A app swaps; node $A photos <folder>                   # added later
node $A app pulse --seed 72000 --repair order,look,size,rects,fallback,brake       # the repairs
```
