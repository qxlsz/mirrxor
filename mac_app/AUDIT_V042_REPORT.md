# Mac app 0.4.2 stack: audit results

**Verdict: HOLD.** Do not merge or release `d8fefff` yet. Seven of 23 release-blocking checks fail. None of them needs a redesign: in a scratch copy, 25 added and 6 removed lines closed all seven, and the gate then passed.

| Layer | Verdict | What decides it |
|---|---|---|
| Camera guard, `4f54e2b` | **HOLD** | The capture process dies with many USB webcams (S1) |
| Face lock, `56220c1` | **HOLD** | It stops the app when a person alone leans sideways (F1), misses two people at the start (F2), measures a bystander (F3) and erases the coverage record (L1, L2) |
| Short windows, `d8fefff` | **HOLD** | One number: the noise limit is too low (W1). This layer is the closest to ready |
| **Release 0.4.2** | **HOLD** | All of the above |

- **Findings:** 7 High, 9 Medium, 9 Low. Each has a test in `test_v042_audit.py`.
- **Order of work:** 52 checks with limits and predictions were pushed in `b988899`, before the first probe. IDs such as S1 are rows of [the plan](AUDIT_V042_PLAN.md).
- **Who:** code by another AI agent (Antigravity), audit by a Claude agent (Claude Opus 5.6). No human has reviewed either.
- **Everything is synthetic.** No camera was opened and no image was built. All reviewed files are unchanged.

**Today** means the released path, without the face lock and short windows. An **epoch** is one uninterrupted lock on one person.

## 1. High findings

### 1.1 Many USB webcams end the capture process (S1)

Many USB cameras list single frame rates such as 30.000030. The guard treats that as 30 and sets exactly 1/30 s. macOS raises an exception, Swift cannot catch it, and the capture process dies. The user sees "Capture failed", on every Start.

- **Where:** `CameraISPGuard.swift:71` (tolerance of 0.001 fps), `:856`, `:878` and `:909`.
- **Cameras:** a Logitech C920 and a 2016 MacBook Pro [list 30.000030 and no rate of exactly 30](https://bugzilla.mozilla.org/show_bug.cgi?id=1382433#c21). Cameras that list a range, such as 1 to 30, are fine.
- **Evidence:** I ran the setter that macOS 27.3 itself uses for USB cameras, on an empty dummy object. It raises `NSInvalidArgumentException` for 1/30 s and accepts the listed 0.0333333 s. SDL [met the same refusal](https://github.com/libsdl-org/SDL/issues/16975) with a real Logitech BRIO this month. A real C920 with MirrXor remains to be tried.
- **Why the stack's tests missed it:** their stand-in camera accepts any duration (`test_camera_bridge.swift:111`).
- **Fix (tried):** use the nearest duration that the camera lists, between `minFrameDuration` and `maxFrameDuration` of its range.

### 1.2 Leaning sideways stops the app and blames other people (F1)

One person alone who leans sideways gets "Multiple faces detected. Paused for privacy. Restart only when alone." The capture ends, and so does the iPhone link. Today the same movement at most restarts the window.

| Lean within 0.4 to 1.0 s | Scripted boxes, 60 each | Real face detector on a drawn face, 24 each |
|---|---:|---:|
| 0.3 of the face box, about 6 cm | 7% stop | 0% |
| 0.5, about 10 cm | 77% | 71% |
| 0.8, about 16 cm | 78% | 79% |

Centimetres assume a face 14 cm wide. Sitting is fine: no false stop in 8 simulated minutes with the real detector. So is leaning towards the screen, up to 1.35 times the size.

- **Where:** a single face that moves by more than a quarter of its width between two detections gets the reason `unmatched_foreground_replacement` (`face_lock.py:813-821`). That reason is on the list for several people (`face_lock.py:31`, used in `capture.py:186`).
- **Fix (tried):** report several faces only if the detector saw more than one. Otherwise restart the window.

### 1.3 Two people at the start are not noticed (F2)

If two people sit in front of the camera from the first frame, the app says "Waiting for a face" and the camera stays on. Today it stops at once, and README step 5 promises that.

- **Where:** `face_lock.py:535` refuses to choose, and `capture.py:187` reports that as a missing face.
- **Fix (tried):** report several faces when that is the reason.

### 1.4 When the user looks away, the app measures the person behind (F3)

The user was measured at 73 to 74 BPM, with a smaller face behind that had 114. The user turned away at 15 s. At 26.5 s the app showed 112 BPM, the bystander's pulse, without a stop or a message. That person never consented. Today a second face stops the app at once.

The reverse also hurts. If the user looks away for 2 s with anyone behind, the app stops when they look back.

- **Where:** after a reset the lock takes any large enough face (`face_lock.py:667` and `:685`).
- **Fix (tried):** once a second face has been seen, losing the lock ends the capture.

### 1.5 The coverage record forgets everything before the last lock (L1, L2)

The Session card promises parts that "add up to the session timer" (`README.md:96`). Each new epoch erases them. The same numbers go into the exported trace and research copies, where losses then look smaller than they were.

| Session | Released app | This stack |
|---|---:|---:|
| 33.0 s with 4.0 s without a face, on the card | 33.0 s, 4.0 s without a face | 11.3 s, 0.0 s without a face |
| The same, in the exported JSON | adds up, checked with a longer session | 11.3 of 33.0 s |
| 27.0 s, ended by a real second face, in the JSON | not run | 0.0 of 27.0 s |

This happens in every session, because the first lock already starts an epoch.

- **Where:** `session_quality.py:655` resets the whole tracker, called from `app.py:577`.
- **Fix (tried):** end only the current reading and keep the totals. Three tests demand the erasing and must change: `test_face_lock.py:600` and `:687`, `test_short_window_pos.py:781`.

### 1.6 Smoothed noise can show an early number (W1)

A picture without a pulse, with noise smoothed over 5 to 9 frames, gave a false early number in 11 of 273 windows. My limit was 1%. These came from 2 of 24 sessions, so I added 200 more: 1.7% of windows, 7% of sessions.

For scale, today's 20 s check accepts 131 of 264 windows of the same noise. The new check is much stricter, but at 20 s the old one takes over again.

- **Where:** the signal share of 0.35 in `short_window_pos.py:52`.
- **Fix (tried):** 0.50 for windows under 20 s gives 0 of 273. It cost nothing on clear pulses. With a third of the pulse strength it kept 76% of windows instead of 82%, with a quarter 29% instead of 41%. `test_short_window_pos.py:184` fixes the old value.

## 2. Medium findings

| ID | What happens | Fix |
|---|---|---|
| **S2** | After a session, Center Stage stays off for MirrXor although the user had it on. Criterion I1 of the stack is reported as passed, but the test leaves out this value (`test_camera_isp_guard.py:353`) | Restore the switch before the mode, `CameraISPGuard.swift:792` (tried, one line) |
| **F4** | README step 5 says a second face stops capture. Small ones are now ignored without a word | Change the text, and say on screen that someone is in view |
| **F5** | A swap within one missed detection keeps the epoch. A's rate stayed for 6 to 8 s in all 12 sessions with the same skin, on both paths. Today: none. With 8% redder skin: none | After a re-attachment, demand the 5 s check. Restart the window on the private path, which has no such check. Not tried |
| **F9** | A face within 4% of the picture's edge is never locked. The app says "Waiting for a face". Today it is measured | Tell the user to move to the middle |
| **W8** | After a swap with visibly different skin and rates 6 to 15 BPM apart, the old number came back in 8 of 24 sessions, 6 to 11 s after the swap, for up to 4 s, marked early or bridged. In all eight the rates were less than 10 BPM apart. Today: none | Show the rate of the stretch after the disturbance, not of the whole window. Not tried |
| **L5** | The trace keeps schema 1, but accepted windows can now be 10 s long and provisional. `start_s` can be negative. The README explains neither | Schema 2, and describe the new fields |
| **L6** | When someone else sits down, their camera numbers are paired with the first person's Watch: 2 of 3 pairs, mean error 23 BPM. Today does the same, but this stack knows about the change | Mark new epochs in the trace, and stop pairing |
| **P3** | Five files say 0.4.1: `Public.spec`, `updater.py`, `public_audit.py` and both READMEs. An image built from this commit would offer itself 0.4.2 forever | Raise all five together, and the test that demands 0.4.1 (`test_camera_isp_guard.py:155`) |
| **P7** | The research behind short windows asks for a silent check in consented sessions before they are on by default. The stack's own decision repeats that. None is recorded, and they are on (`capture.py:295`) | Do the check, or ship with it off |

The comments in `short_window_pos.py:16-18` say that lost faces are never bridged and that swaps never carry a number over. F5 and W8 show both. So did the source research, which found the old number in 8 of 8 swaps with nearly the same skin.

## 3. Low findings

- **S5:** the status keeps saying `is_locked` after macOS has dropped the frame-rate lock.
- **S6:** the release library exports two functions that the app never uses. One of them opens a system window.
- **S8:** a list in `severity` raises `TypeError` in `isp_guard_bridge.py:101`, although the function promises to fail closed. Our own library never sends that.
- **F7:** `PrimaryFaceLock.reset()` keeps its clock, so an earlier timestamp raises `ValueError`. `capture.run` ends before that.
- **W14:** a 12 s clip in a loop now shows three early numbers. Today none.
- **L4:** `Session` counts a 12 s window without flags as a full one. The screen and the coverage would not. This decoder always sends the flags.
- **L7:** a new epoch would not pause Personalize. It is paused in both builds anyway.
- **L9:** windows measured under Studio Light look like any other in the trace.
- **P9:** both READMEs still promise the first number after 20 s.

Seen on the rendered screen, without a test: "0/6 usable windows" next to six early numbers, no legend for the gold dots, and the hint is cut off when Portrait and Studio Light are both on.

## 4. What held

- **Swift:** 13 kinds of trouble (denied, unplugged, interrupted and so on) gave the documented code and released the camera settings. The status call never wrote past its buffer. 1,000 open and close cycles grew by 3 MB, and a second thread asking during 200 cycles got only complete answers. The type check is clean.
- **Epochs:** 200 random scripts with 811 new epochs left no older sample, no window across an epoch and no step back in the IDs. Broken boxes caused no exception and no lock.
- **Swaps with visibly different skin and a rate 16 to 40 BPM away, or a photo:** no old number in 36 sessions, also right after the early number at 12 s (W7).
- **Labels and exclusion:** all 4,224 checked numbers carried the right flags. No early or bridged number reached a pair, the error figures, the CSV, the aged display or Personalize (L3, W10).
- **Accuracy:** live faces were read within 1.4 BPM from 10 s on. With a rate changing by 1 BPM per second, early numbers were within 1 BPM of their window's mean and up to 9 BPM behind the current rate. With glances and white-balance steps, 0 of 387 added numbers were over 10 BPM off, and the time with a number rose from 138 to 525 of 960 s.
- **Cost:** 12 ms of processor time per second in the worst case, on an M5 Max.
- **Fidelity:** the port made the same decision as the research code in 99.2% of 1,422 seconds, with identical BPM.
- **Packaging:** all modules are bundled, no microphone, no new permission. Personalize is paused, branding and update checks are intact.

**Three decoys say less than they seem.** Noise with a rhythm fooled today's app and this stack in all 24 sessions, and pulsing light in the same 14 of 24. The false number now comes at 10 and 15 s instead of 20 s. My head sway fooled neither.

## 5. Merging with `origin/main` at `19f8449`

- **No conflict.** The stack is not a fast-forward and needs a merge. In `mac_app/`, main changed only the READMEs and the icon, which this stack leaves alone.
- On the merged files the portability check and the type check are clean, the new icon builds, and the tests of the touched modules pass.
- The audit suite was run on `d8fefff`. The merged Python and Swift files are the same, except for `icon.py`.
- `mac_app.test_icon` is on main but not in the test list of `Build.command`.
- **A newer branch inherits everything.** `qxlsz/sprint-mac-vision-integration` at `03e395d` builds on this stack. I ran the suite on it: all High and Medium findings are still there. I did not audit its own changes.

**The stack's own tests:** 281 passed, 3 were skipped because they need the private weights, none failed. Nine more need over 180 MB and were stopped at that limit, so they are not confirmed: three in `test_loop`, two each in `test_short_window_pos` and `test_soak`, one each in `test_camera_resume` and `test_camera_bridge`.

## 6. For the fix sprint

1. Fix the seven High findings. `MAC_V042_AUDIT_GATE=1` demands these and every other H row that the suite can test.
2. Give the stand-in camera real limits: `minFrameDuration`, `maxFrameDuration` and an exception outside them. Without that, the S1 fix does not compile against `test_camera_bridge.swift`.
3. Change the four tests that demand the present behaviour (1.5 and 1.6).
4. Decide on each Medium finding. `MAC_V042_AUDIT_GATE=2` demands them too.
5. Raise the version, merge main, run both suites again, then build.

**If only one part should ship soon, take short windows with the 0.50 limit, without the face lock.** I checked that they work alone: a missed face still clears the window, as today, and the next person got only their own number. P7 still applies.

## 7. Predictions that were wrong

| Row | Expected | Found |
|---|---|---|
| W1 | Holds | Fails on smoothed noise |
| W2 | 15 to 35 points more fooled sessions | No difference, since today's app was already fooled in all of them |
| W11 | 60 to 75 ms | 12 ms |
| F1 | 35 to 60% at half a box width | 77% |
| F10 | False stops from 8% detector jitter | From 4%, 1 of 10 minutes. The real detector on a drawn, still face jitters by less than 1% |
| W9 | With nearly the same skin, a swap at 12 s shows A's number for 3 to 8 s, today none | 1 to 10 s in 6 of 12 sessions. Today in 3 of 12 |

My first stand-in for S1 could have been stricter than macOS. That is why I ran Apple's own setter. It agrees in all six cases.

## 8. What only a real camera can show

- MirrXor with a real C920 or similar, before and after the S1 fix.
- Whether macOS keeps the frame rate after the session starts, and how dim rooms look when the camera may no longer slow down.
- Whether switching Center Stage off works from the capture process.
- How often a real detector loses or moves a face. My drawn face cannot answer that.
- Accuracy on people.

## 9. How to repeat this

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 QT_QPA_PLATFORM=offscreen
python -m unittest mac_app.test_v042_audit                            # 50 tests, 46 s, passes on d8fefff
MAC_V042_AUDIT_GATE=1 python -m unittest mac_app.test_v042_audit      # fails on 7 rows until they are fixed
python -m mac_app.test_v042_audit F1 W1 W8                            # full tables of these rows
```

Run one test class per process to stay under 180 MB.

- **Added later**, marked in the suite and without influence on any verdict: the drawn face (F1R), Apple's own setter, looking away for 2 s, the stop by a second face in L2, and negative starts in L5.
- **Run once, not in the suite:** the 200 extra noise sessions, weaker pulses, leaning towards the screen, short windows without the lock, and the rows W12 (research code), P2 (merge) and P8 (the stack's own tests).
- **Memory:** the Python side stayed under 180 MB. The Swift compiler did not: 199 MB for the library, and 1.1 GB once for the first type check, while it built its module cache.

## 10. The changes I tried

They close S1, S2, F1, F2, F3, L1, L2 and W1 in a scratch copy of `d8fefff`, with gate 1 passing. They are a proof that small changes suffice, not a finished patch. After them, the tests named in 1.5, 1.6 and section 6 have to change.

One side effect to weigh: after a single false detection of a second face, every later loss of the lock ends the capture.

<details><summary>25 added and 6 removed lines</summary>

```diff
--- a/mac_app/CameraISPGuard.swift
+++ b/mac_app/CameraISPGuard.swift
@@ -304,2 +304,3 @@
     var minSupportedLockedVideoFrameDuration: CMTime { get }
+    func listed(_ duration: CMTime) -> CMTime
 
@@ -447,2 +448,9 @@
         return .invalid
+    }
+
+    /// The nearest duration that the active format lists. AVFoundation raises for any other.
+    public func listed(_ duration: CMTime) -> CMTime {
+        device.activeFormat.videoSupportedFrameRateRanges
+            .map { min(max(duration, $0.minFrameDuration), $0.maxFrameDuration) }
+            .min { abs(($0 - duration).seconds) < abs(($1 - duration).seconds) } ?? duration
     }
@@ -792,2 +800,3 @@
             if saved.mode == .user {
+                systemEffects.isCenterStageEnabled = saved.enabled
                 systemEffects.centerStageControlMode = .user
@@ -877,3 +886,3 @@
 
-        let targetDuration = cmTimeForFPS(selectedFPS)
+        let targetDuration = device.listed(cmTimeForFPS(selectedFPS))
         var clearedAutoVFR = false
@@ -1166,2 +1175,3 @@
 
+        func listed(_ duration: CMTime) -> CMTime { duration }
         func lockForConfiguration() throws {}
--- a/mac_app/capture.py
+++ b/mac_app/capture.py
@@ -75,2 +75,4 @@
         self.last_epoch_reset = False
+        self._faces = 0  # Faces in the newest detection.
+        self._crowd = False  # A second face was seen since Start.
 
@@ -144,2 +146,4 @@
             detections = detections_from_boxes(raw_faces, scale=scale)
+            self._faces = len(detections)
+            self._crowd = self._crowd or self._faces > 1
         else:
@@ -182,2 +186,6 @@
 
+        # F2 and F3: two faces without a clear main one, or any face after the locked one was lost beside another.
+        rivals = self._faces > 1 and out.lock_state == LockState.UNLOCKED.value and "acq_" in out.reason
+        if rivals or (self._crowd and self._faces and self.lock.identity_epoch):
+            return self._blank("multiple_faces")
         if out.lock_state == LockState.ACQUIRING.value:
@@ -185,3 +193,3 @@
         if out.lock_state == LockState.REACQUIRE_OR_RESET.value and is_multi_face_reset_reason(out.reason):
-            return self._blank("multiple_faces")
+            return self._blank("multiple_faces" if self._faces > 1 else "motion")  # F1: one face that moved.
         return self._blank("face")
--- a/mac_app/session_quality.py
+++ b/mac_app/session_quality.py
@@ -654,5 +654,6 @@
         """
-        self.reset()
-        if t is not None and _is_finite_number(t):
-            self.record_start(float(t))
+        # L1 and L2: only the current reading ends. The session's totals stay.
+        self._fresh_age = None
+        self._stale_counted_for_reading = False
+        self._active_is_early_provisional = self._active_is_masked = False
 
--- a/mac_app/short_window_pos.py
+++ b/mac_app/short_window_pos.py
@@ -51,3 +51,3 @@
 OUTLIER_FACTOR: float = 2.5
-STRICT_SHARE: Mapping[int, float] = {20: 0.35, 16: 0.35, 12: 0.35, 10: 0.35}
+STRICT_SHARE: Mapping[int, float] = {20: 0.35, 16: 0.50, 12: 0.50, 10: 0.50}
 MAX_LOST_FRACTION: float = 0.40
```

</details>
