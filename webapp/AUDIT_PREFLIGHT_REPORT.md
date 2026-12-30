# Audit report · unified webapp preflight candidate at `2bf7fa0`

## Verdict: HOLD

Do not deploy `2bf7fa0` to `https://mirrxor.com` as it is. One of its four guards, the flicker veto, takes correct heart rates away from people
who have no flickering lamp at all. It happens to people who sit still, for about 16 seconds after someone walks past behind them, and to people with dark
skin when their face is close to the camera. The live version `ff7b5dc` shows the right rate on the same frames.

The cause is one measuring rule, and it can be repaired. A repair was tried on a scratch copy. It passes every limit of this audit on both seed ranges and
stops more real lamps than the candidate. So this is a short way back, not a rejection of the idea.

| What | Verdict | Condition |
|---|---|---|
| The branch as it is, merged and deployed | **HOLD** | Two High findings |
| `flicker_veto.mjs` allowed to remove a reading | **HOLD** | Repairs 1 and 2 |
| `flicker_veto.mjs` shown in Settings only, reading kept | CONDITIONAL-GO | Repair 3. No reading is lost, but no lamp is stopped that fools the live version |
| `cg_gate.mjs`, lighting hint | CONDITIONAL-GO | Repairs 3, 6 and 7 |
| `compression_guard.mjs`, capture label | CONDITIONAL-GO | Repair 8 |
| `klt_tracker.mjs`, only on request | **GO** | Off by default, confirmed |
| Feedback and `/privacy` | CONDITIONAL-GO | Repairs 4 and 5 before the deployment |
| Merge mechanics | fine | No conflict with `main`, now at `0d17bbd`. A merge commit is needed, no fast-forward |

Plan and limits were pushed as `92cc560` before any candidate code ran, the test file as `20e5212` before the locked runs. No reviewed file was changed.

## Reproduced

| Claim of the candidate | Result here |
|---|---|
| 179 of 179 Node tests | **189 of 189**. The 179 leave out the 10 tests of `relay.test.mjs`. `ff7b5dc` passes 120 of 120 the same way |
| Both Chromium tests | Pass, 4.6 s and 45.8 s, one after the other |
| `webapp/api/` holds only `router.mjs`, no new npm package | Confirmed |
| `model_runtime.mjs` untouched | Byte-identical to `ff7b5dc` |
| Peak memory below 220 MB | Not reproduced. 304-360 MB in one process here |

## High findings

### H1 · Correct readings vanish although no lamp flickers

Share of right readings of `ff7b5dc` that `2bf7fa0` withholds. A person sits still and only breathes. The square brackets hold 95% intervals over whole sessions.

| Scene without any lamp | Seeds 41000 | Held-out seeds 42000 | Tried repair |
|---|---:|---:|---:|
| Bright wall, level 120 | 22.8% [5-41] | 18.9% [7-31] | 0% / 0% |
| Dim wall, level 45 | 35.3% [18-52] | 35.6% [21-51] | 0% / 0% |
| Dark wall, level 24 | 40.0% [19-58] | 46.4% [34-63] | 0% / 0% |
| Dim wall, bright window on one side | 50.8% [44-57] | 41.9% [18-69] | 0% / 0% |
| Same three walls, a very quiet camera | 3.3 / 10.6 / 16.7% | 2.5 / 5.8 / 7.5% | 0% / 0% |
| A hand beside the face for 1.5 s | 9.4 s lost [8.6-10.3] | 8.6 s [6.6-10.5] | 0 s / 0 s |
| Someone walks past behind for 2.5 s | 16.1 s lost [14.6-17.8] | 17.0 s [15.5-18.6] | 0 s / 0 s |

On the real page in Chromium: true rate 87, page shows 87, someone walks past, and the reading is gone for 18 s. The dial says "Weak signal", the settings say "Vetoed (V3)".

**Cause.** Rule V3 is meant to find lamp stripes. It divides the strongest vertical pattern at the user's heart rate by the median over all patterns and
rates (`public/flicker_veto.mjs:815-859`). Any brightness change that neighbouring rows share wins that comparison, with or without a rhythm, at whatever rate it is asked about:

| 40 windows each, V3 limit 13.5 or 16 | Asked at 60 | 80 | 100 | 120 | 150 |
|---|---:|---:|---:|---:|---:|
| Wall drifts at random by 1%, no rhythm | 463 | 240 | 149 | 128 | 66 |
| Real stripes at 80 a minute, 0.3% | 7 | **13,025** | 7 | 6 | 5 |

- The strips reach down to the shoulders. A shirt edge that moves by one pixel with the breath is enough.
- A wall whose brightness wanders by 0.75% is vetoed in 98.8% and 97.8% of windows, by 0.5% in 46.8% and 40.8%. The project's own clean-face generator uses 0.5% on the face and 0.25% on the
  wall. At 0.25% nothing is vetoed.
- The brightness floor of all three rules looks at the whole heart-rate band (`:737-750`, `:1327`, `:1335`, `:1353`), so ordinary sensor noise passes it on a dark wall. With the
  noise and frame times of the project's own simulator, a wall at 24 with one usable side is vetoed in 33.0% and 33.3% of windows. The project's limit is 2%.
- Frame times that vary by 1 ms already switch on the stricter "danger" limits (`:979`). That was so in every uneven window and on the real page.
- A row band without usable pixels is stored as brightness 0 (`public/camera.js:550`), and 15% of such frames are tolerated (`:809`). Six bands blank for one second: vetoed in 63.0% and 69.5% of windows.

The existing tests could not see this. All of them draw an oval on a flat, noise-free wall, with even frame times and no shoulders.

### H2 · Dark skin loses its reading close to the camera

Faces 45-80% as wide as the picture, as on a phone. Quiet camera, light from the front and from one side.

| Skin group | Seeds 41000 | Held-out seeds 42000 | Tried repair |
|---|---:|---:|---:|
| I-II | 0 of 960 lost | 0 of 959 | 0 / 0 |
| III-IV | 0 of 960 | 0 of 960 | 0 / 0 |
| V-VI | **188 of 960, 19.6%** [7-35] | **197 of 960, 20.5%** [5-37] | 0 / 0 |
| V-VI, light from one side, face 60% and 80% wide | 186 of 320, 58.1% | 152 of 320, 47.5% | 0 / 0 |

The live version reads all of these windows correctly. **Cause.** The skin rule stops at brightness 28 (`public/face_tracker.mjs:63`), while the strips accept pixels from 20
(`public/camera.js:422-425`). The shaded side of a dark face is therefore not skin. The face box becomes too narrow, and the person's own cheek and hair end up in the "background",
up to 20% of a strip. Head sway of a quarter of a pixel then sets off V3. This is the self-veto that the module promises to avoid.

I had expected some leakage but no veto. That was wrong.

## Is the veto worth repairing? Yes

Its own benchmark could not answer that, because it compared the veto with an unguarded estimator. Against the estimator that is live:

| | Live `ff7b5dc` | Candidate | Tried repair |
|---|---:|---:|---:|
| The project's 260 lamp windows (`923f375`), wrong readings | **0** | 0 | 0 |
| 12,000 random lamps, lamp read as a pulse | 1,395 | 27 | **0** |
| Same lamps, right readings kept, of 1,401 | 1,401 | 1,253 | **1,401** |
| Whole frames, stripes of one turn per frame, 80 windows | reads the lamp in 80 | 0 | 0 |

In the scenes the veto was built for, the live version already refuses on its own. But it can be fooled by stripes that make about one full turn per frame, because they cancel
in its own margin check. There the veto is the only protection.

## Medium findings

| | Finding | Evidence |
|---|---|---|
| **M1** | **Feedback is refused that the live site accepts.** The statistics grow from 11 to 29 fields, but the server still cuts at 1,024 bytes (`lib/relay.mjs:47-56`). Without a note a report now has 715 bytes instead of 309 | Through the real router: notes the page allows (180 characters) get HTTP 400 in Hindi, Tamil and Chinese above 99 characters, in Cyrillic and Arabic above 149. The user reads "Check your connection and account". The Chromium test answers this address itself, so it cannot notice |
| **M2** | **18 new fields leave the device unnamed.** `/privacy` section 3.6 (`public/privacy.html:105`) lists what a report contains. Camera resolution, lighting, flicker and tracker data are missing. So are the 11 older fields | 0 of 29 fields named. The summary shown before sending names only the model |
| **M3** | **Counters and hint fall behind.** `publish()` drops repeated messages (`public/camera.js:969-976`), and the results travel inside them | 24 vetoed windows are counted as **1** in Settings, CSV and feedback, 24 red windows as 1. After the light was repaired the old hint stayed for 9 and 10 s |
| **M4** | **"Uneven light" in perfectly even light, more often on darker skin.** Rule CG5 takes blue-channel noise for a difference between the cheeks (`public/cg_gate.mjs:132`). Known since `49eaf43` | Locked camera, neutral light, 1,440 windows per group: "Uneven" or "Colored light" is shown in 2% for I-II, 35% for III-IV and 53% for V-VI. Red beside a right reading: 1% and 11% in neutral light, 53% and 81% in warm light (I-II and III-IV, V-VI gives no reading there). A quiet camera shows none of it |
| **M5** | **No hint where it is too dark.** The lighting check needs 20 s of accepted frames first | V-VI at 8-25 lux: no reading, and the page says "Collecting 20 s" without end, or even "Lighting good". I-II is still read at 8 lux |
| **M6** | **The capture label promises too much.** `captureMeta()` always reports raw frames without a bitrate (`public/camera.js:957-963`), so the 0.015 bppf rule can never judge anything here | Every setting gives "Uncompressed canvas … Pass" (`public/compression_guard.mjs:1280`). Many webcams deliver compressed video |

## Low findings

- With only a Bluetooth strap or a paired Watch, Settings shows "Checking" and "Collecting 20 s" although the camera is off (`public/dashboard.js:445`, `:500`).
- The lighting check is wrapped in `try`, the flicker check beside it is not (`public/camera.js:1126-1145`). An error there would end the session with "Camera unavailable". No input was found that causes one.
- A model name from a weight file can still start a spreadsheet formula in the CSV. The same line is live today.
- `cg_gate.mjs` is 7 bytes below the 16,000 its own test allows. Any repair there has to raise that limit or shorten the file.
- 160 KB more script (42 KB compressed) on every visit. One evaluation takes 7.6 ms of processor time instead of 4.1.
- The KLT centre uses the new x while it computes the new y (`public/klt_tracker.mjs:280`). One pixel off in a fast turn, corrected by the next keyframe.
- `plainMediaRecorderOutcome()` looks for four codes that its validator never emits (`public/compression_guard.mjs:1171-1180`). The path is unused.
- One flicker test reads its reference from commit `923f375`, which is not on `main`. Without that commit at hand it fails.

## What held

| Probe | Result |
|---|---|
| **P1** Strip geometry | 5,000 boxes on six screens, NaN and out-of-frame boxes included: no error, no NaN, no read outside the frame, no pixel of the locked face box |
| **P6** KLT off by default | Twelve odd `?klt` values stay off. No KLT buffer, no call. All compared messages equal `ff7b5dc` except for vetoes, waveform included |
| **P7** KLT switched during a session | At most one frame more than 3% of the width off. 20 starts and stops leave no timer and no callback |
| **P8** Hostile input | 544 hostile values refused. No new formula, no HTML, no prototype change |
| **P10** CSP and Vercel | Eleven production files identical to `ff7b5dc`, no inline code, one API file |
| **P11** Three minutes at 30 fps | Memory grows like the live version, by 0.5 MB a minute until the repeat check is full. 95% of frames within 0.9 ms, evaluations within 15.5 ms of processor time |
| **P17** Safari's engine | 52 of 52 decisions identical |
| **P18** Real lamps are stopped | 683 of 699 and 685 of 696, limit 95% |
| **P19** Merge | 189 of 189 web tests and the 129 listed bench tests on the merged tree with `main` at `0d17bbd` |

## From HOLD to GO

Each repair was tried on the scratch copy. The patch for 1, 2, 3 and 7 is at the end.

| | Repair | Closes | Before the deployment |
|---|---|---|---|
| 1 | **Measure the line, not the band.** In the browser path take the strength of the brightness line at the candidate rate and compare it with neighbouring rates (9 to 30 a minute away), for V3 within the same vertical pattern. All limits stay, the line needs half the brightness floor and has to stand out 30 times. `evaluateWindowVeto()` stays as it is, so the Python parity test still passes | H1 | yes |
| 2 | **Keep the user out of the strips.** Treat dark warm pixels (brightness below 60, red above green, red at least 8 above blue) as skin there. Keep the last brightness of a row band without usable pixels instead of 0 | H2, H1 | yes |
| 3 | Send a message whenever a window was judged | M3 | yes |
| 4 | Allow 2,048 bytes for feedback only. Every other address keeps 1,024 | M1 | yes |
| 5 | Name the statistics in `/privacy`, `docs/privacy-policy.md` and the summary shown before sending, and state the new size | M2 | yes |
| 6 | Take the noise both cheeks carry out of CG5, and answer noise with "Too dim" instead of "Colored light" | M4 | yes, or hide the red colour until then |
| 7 | After five dark seconds without a usable face say "Too dim". Near the edge, V-VI at 25 lux, the tried version could still say "Lighting good" | M5 | may follow |
| 8 | "Camera frames" instead of "Uncompressed canvas" | M6 | yes, one word |
| 9 | Bind the two Settings rows to the camera instead of the session | Low | may follow |

**Quick way out.** If the site has to ship now: keep the flicker result in Settings but let it remove nothing (`public/camera.js:1146-1155`), and do 3, 4, 5, 6 and 8. Nobody loses a
reading then, and the site is as easily fooled by one-turn stripes as it is today.

**Gate for the repair branch**

```bash
cd webapp
WEB_PREFLIGHT_AUDIT_GATE=1 node --test test/preflight_unified_audit.test.mjs                                  # quick, about a minute
WEB_PREFLIGHT_AUDIT_GATE=1 WEB_PREFLIGHT_AUDIT_FULL=1 WEB_PREFLIGHT_AUDIT_SEED=43000 node --test test/preflight_unified_audit.test.mjs   # full size, fresh seeds
CHROMIUM_PATH=<binary> WEB_PREFLIGHT_AUDIT_GATE=1 node --test --test-name-pattern='^P20' test/preflight_unified_audit.test.mjs          # the real page
```

The repaired copy passes 21 of 21 gate tests on seeds 41000 and on 42000, where the candidate fails 13. At full size its numbers are the ones in the tables above. It also fires on all 260 of the
project's lamp windows when asked at the lamp's rate, drifting lamps included. Both Chromium tests pass, and on the real page the reading stays when someone walks past. Three of the
candidate's own 189 tests have to change with it: two expect the old label, one the size of `cg_gate.mjs`.

## How far to trust this

- **The gate can fail in both directions.** A veto that always fires fails P2, P3 and P4. One that never fires fails only P18. Sixteen deliberate breaks of the code were each noticed by the must-hold test meant for them.
- **Everything is synthetic.** No real recording with a visible background was at hand. How often a real room exceeds the brightness floor is therefore open. That V3 cannot tell stripes from
  other shared brightness changes does not depend on the scenes. A few minutes of real webcam video in ordinary rooms would settle the rest.
- **Camera noise.** Measured in the scenes, the locked camera has 0.15 levels of noise per patch and 0.09 per row band. The project's simulator has 0.16 and 0.18. A good webcam in good light is quieter,
  so a quiet one stands beside it (0.03 and 0.02). With the locked one the live version reads no dark skin at all, and medium skin in only 19% of windows of the second range.
- **The repair was tuned on development seeds (45000-49000) only.** Its first version passed on one seed and failed on two others. Please run the gate on several, and let someone else review the patch.
- The full-size runs of P2 to P5 were split into parts that print without judging. Their numbers were held against the limits afterwards, and the unsplit gate was run on both ranges.

**Changes against the plan.** Added after the lock: the quiet camera, the random wall drift, blank rows, the bright window, finer noise, long hair (nobody lost a reading there), the real page and
the project's own benchmark against the live estimator. Row noise came out at 0.09 levels instead of the announced 0.18, which favours the candidate. P4 counts only sessions in which the live version reads at least
half of the windows, as the plan demands. Two smoke sessions and the quick default run had touched seed 41000 before the freeze, seeds 42000 were untouched. The frozen P11 failed once on wall-clock time while other jobs
kept the machine at a load of 64, so the table gives processor time.

**Wrong predictions.** P2 (expected harmless leakage), P5 (expected dark skin to see the wrong hint beside a right reading, it was medium skin), P7 (expected 5-10 misplaced frames, found at most one) and P4 (expected 15-20 s for both
events, a hand costs 9 s).

## Appendix · The tried patch for repairs 1, 2, 3 and 7

Against `2bf7fa0`, from the root of the repository. The rest of the repairs are one-line changes at the places named above.

<details><summary>177 lines, <code>flicker_veto.mjs</code> and <code>camera.js</code></summary>

```diff
--- a/webapp/public/flicker_veto.mjs
+++ b/webapp/public/flicker_veto.mjs
@@ -97,2 +97,8 @@
 const PATCH_NAMES = Object.freeze(["L1", "R1", "L2", "R2"]);
+// The brightness floors were set for the noise of the whole band. One line holds far less noise, so half of them is enough.
+const LINE_GAIN = 2;
+// Lamps stand out hundreds of times from neighbouring rates, chance peaks five to fifteen times.
+const SHARP = 30;
+const HANN200_SUM = 99.5;
+const HANN_ROWS_SUM = 15.5;
 
@@ -860,2 +866,52 @@
   }
+}
+
+// Neighbouring rates that tell what the background does without a lamp at the candidate rate.
+const NEAR = [9, 12, 15, 18, 21, 24, 27, 30].flatMap((d) => [-d, d]);
+const span = (bpm, lo, hi) => {
+  const out = [];
+  for (let k = Math.max(lo, bpm - 3); k <= Math.min(hi, bpm + 3); k++) out.push(k);
+  return out;
+};
+
+// Strength of the brightness line at the candidate rate, and how far it stands out from neighbouring rates.
+// A lamp gives a sharp line. Sensor noise, drifting light and movement do not.
+export function lineAt(xs, bpm, basis = getDefaultBasis()) {
+  const dc = Math.abs(mean(xs));
+  if (dc < 1e-9) return { rms: 0, snr: 0 };
+  const w = basis._windowedCentered(boxcar3x2Decimate3(xs), basis.hann200);
+  const power = (k) => dot(w, basis._c200Dec.get(k)) ** 2 + dot(w, basis._s200Dec.get(k)) ** 2;
+  const peak = Math.max(...span(bpm, 42, 180).map(power));
+  const near = median(NEAR.map((d) => bpm + d).filter((k) => k >= 30 && k <= 210).map(power));
+  return { rms: (LINE_GAIN * Math.SQRT2 * Math.sqrt(peak)) / (dc * HANN200_SUM), snr: peak / Math.max(near, 1e-18) };
+}
+
+// The same for travelling stripes: every vertical pattern is compared with itself at neighbouring rates.
+export function stripesAt(rows, bpm, basis = getDefaultBasis()) {
+  let dc = 0;
+  const series = rows.map((row) => {
+    dc += mean(row) / rows.length;
+    return basis._windowedCentered(boxcar3x2Decimate3(row), basis.hann200);
+  });
+  if (dc < 1e-9) return [0, 0];
+  const target = span(bpm, 39, 183), near = NEAR.map((d) => bpm + d).filter((k) => k >= 30 && k <= 210);
+  const spectrum = new Map([...target, ...near].map((k) => [k, series.map((w) => [dot(w, basis._c200Dec.get(k)), -dot(w, basis._s200Dec.get(k))])]));
+  let best = [0, 0];
+  for (let m = 0; m < basis._cy.length; m++)
+    for (const dir of [1, -1]) {
+      const power = (k) => {
+        let re = 0, im = 0;
+        spectrum.get(k).forEach(([a, b], r) => {
+          const c = basis._cy[m][r], s = dir * basis._sy[m][r];
+          re += a * c + b * s;
+          im += b * c - a * s;
+        });
+        return re * re + im * im;
+      };
+      const peak = Math.max(...target.map(power)), rms = (LINE_GAIN * Math.SQRT2 * Math.sqrt(peak)) / (dc * HANN200_SUM * HANN_ROWS_SUM);
+      if (rms < 0.001) continue; // below the lowest brightness floor
+      const ratio = peak / Math.max(median(near.map(power)), 1e-18);
+      if (ratio >= SHARP && ratio > best[0]) best = [ratio, rms];
+    }
+  return best;
 }
@@ -1170,3 +1226,8 @@
 
-function computeBandEvidence(bpm, faceBandTraces, validPatches, bgResRgb, bgResY, basis) {
+function computeBandEvidence(bpm, faceBandTraces, validPatches, bgResRgb, bgResY, basis, onLine = false) {
+  const strength = (xs) => (onLine ? lineAt(xs, bpm, basis).rms : basis.inbandRmsRatio(xs));
+  const share = (xs, dc) => {
+    const [e, snr] = basis.localEnergyAndSnrAt(xs, bpm);
+    return onLine && lineAt(dc ? xs.map((v) => v + dc) : xs, bpm, basis).snr < SHARP ? [e, 0] : [e, snr];
+  };
   const f1Bins = [];
@@ -1214,6 +1275,3 @@
     const pBg = posTrace(br, bg, bb);
-    const v1Pairs = [
-      basis.localEnergyAndSnrAt(yBg, bpm),
-      basis.localEnergyAndSnrAt(pBg, bpm),
-    ];
+    const v1Pairs = [share(yBg, 0), share(pBg, 1)];
 
@@ -1225,4 +1283,5 @@
     const mscP = basis.welchMscFromDfts(pfDft, pbDft, mscBins);
-    const v2MaxMsc = Math.max(maxMapValue(mscY), maxMapValue(mscP));
-    const v2Rms = basis.inbandRmsRatio(yBg);
+    // Coherence with the face counts only if the background has a line at this rate at all.
+    const v2MaxMsc = onLine && lineAt(yBg, bpm, basis).snr < SHARP ? 0 : Math.max(maxMapValue(mscY), maxMapValue(mscP));
+    const v2Rms = strength(yBg);
 
@@ -1245,4 +1304,4 @@
         v2RMsc = maxMapValue(basis.welchMscFromDfts(pfDft, yrDft, f1Bins));
-        v2LRms = basis.inbandRmsRatio(bgResY[lName]);
-        v2RRms = basis.inbandRmsRatio(bgResY[rName]);
+        v2LRms = strength(bgResY[lName]);
+        v2RRms = strength(bgResY[rName]);
       }
@@ -1554,2 +1613,3 @@
         basis,
+        true,
       );
@@ -1562,3 +1622,3 @@
     ) {
-      [rsRatio, rsRms] = basis.rsBanding2DMetrics(rsRowLumaResampled, inRangeBpm);
+      [rsRatio, rsRms] = stripesAt(rsRowLumaResampled, inRangeBpm, basis);
     }
--- a/webapp/public/camera.js
+++ b/webapp/public/camera.js
@@ -423,3 +423,3 @@
         r >= 250 || g >= 250 || b >= 250 || luma < 20 || luma > 235;
-      const isSkin = skinProbability(r, g, b) > 0;
+      const isSkin = skinProbability(r, g, b) > 0 || (luma < 60 && r > g && r - b >= 8); // shaded dark skin stops being "skin" at 28
       const isValid = !isClipped && !isSkin;
@@ -486,3 +486,3 @@
         r >= 250 || g >= 250 || b >= 250 || luma < 20 || luma > 235;
-      const isSkin = skinProbability(r, g, b) > 0;
+      const isSkin = skinProbability(r, g, b) > 0 || (luma < 60 && r > g && r - b >= 8); // shaded dark skin stops being "skin" at 28
       const isValid = !isClipped && !isSkin;
@@ -710,2 +710,4 @@
   let bgVisibleCount = 0;
+  // A row without usable pixels has no brightness. Keep its last one instead of reading it as black.
+  const held = Float64Array.from({ length: N_RS_ROWS }, (_, r) => samples.find((s) => s.bgStrips.rsRowLuma[r] > 0)?.bgStrips.rsRowLuma[r] ?? 0);
 
@@ -747,3 +749,4 @@
     for (let r = 0; r < N_RS_ROWS; r++) {
-      rsRowLumaResampled[r][i] = ra[r] + w * (rb[r] - ra[r]);
+      const from = ra[r] > 0 ? ra[r] : held[r], to = rb[r] > 0 ? rb[r] : from;
+      rsRowLumaResampled[r][i] = held[r] = from + w * (to - from);
     }
@@ -813,2 +816,13 @@
   };
+}
+
+const TOO_DIM = Object.freeze({
+  policy: "calibrated", accepted: false, invalidInput: false, bgVisible: false, severity: "block", headline: "Too dim",
+  message: "Add front light or light theme.", reasons: ["low_light"], advisories: ["recommend_light_theme"], adaptiveMode: "standard_pos",
+});
+// Mean brightness of the middle of the picture, where a face would be.
+function centreLuma(pixels, width, height) {
+  let sum = 0, n = 0;
+  for (let y = height >> 2; y < (height * 3) >> 2; y += 4) for (let x = (width * 3) >> 3; x < (width * 5) >> 3; x += 4) { sum += pixelLuma(pixels, (y * width + x) * 4); n++; }
+  return sum / Math.max(1, n);
 }
@@ -832,3 +846,3 @@
   if (!track.faceLocked && !track.skinPresent) {
-    return { track, reason: "no_face", colors: null };
+    return { track, reason: "no_face", colors: null, dim: centreLuma(pixels, width, height) < 40 };
   }
@@ -873,2 +887,3 @@
         colors: null,
+        dim: centreLuma(pixels, width, height) < 40,
       };
@@ -934,2 +949,3 @@
     previousResets = 0,
+    dimFrames = 0,
     smoothFps = 0,
@@ -970,2 +986,4 @@
       status !== "ready" &&
+      !result.flicker &&
+      !result.lighting &&
       previousStatus === status &&
@@ -1000,6 +1018,6 @@
 
-  function reset(status = "stale", reason = null) {
+  function reset(status = "stale", reason = null, extra = {}) {
     samples.length = 0;
     last = published = undefined;
-    publish(status, { reason });
+    publish(status, { reason, ...extra });
   }
@@ -1081,3 +1099,5 @@
       if (!data.colors) {
-        return reset("unreliable", data.reason || "no_face");
+        // Five dark seconds without a usable face: the light is the reason, and nothing else would tell.
+        dimFrames = data.dim ? dimFrames + 1 : 0;
+        return reset("unreliable", data.reason || "no_face", dimFrames === 150 ? { lighting: TOO_DIM } : {});
       }
```

</details>
