# Mac app 0.4.2 candidate: re-audit results

**Verdict: HOLD. Do not fast-forward `origin/main` to `de91a09` yet.** Two things stand in the way, and neither is in the seven repairs:

1. **The fast-forward is no longer possible.** `origin/main` moved to `0d17bbd` at 21:10, during this audit. The candidate needs main merged in once more. I tried that in a scratch copy: one conflict, in a document, and no test I ran there failed (section 5).
2. **The new noise check (`04641c2`) is still being audited** on `origin/qxlsz/sprint-mac-pos-noise-audit`. Its plan would block on two problems, and I can repeat both through the whole app (section 2).

The Mac work itself is ready. All seven old blockers are closed and stayed closed on every ordinary route I tried. Once both points are settled, this is a **CONDITIONAL-GO**: merge, then close section 3 before an image is built.

| Part | Verdict | What decides it |
|---|---|---|
| Fast-forward as asked | **HOLD** | `0d17bbd` is not an ancestor of `de91a09` |
| The seven old blockers | **Closed** | None could be reached again in an ordinary situation |
| Camera guard, face lock, coverage, exports, build | **CONDITIONAL-GO** | No blocking check failed |
| New noise check | **Open** | Far better than main on noise, worse on coloured light and on dark skin |

- **Findings:** 1 High (the first point above), 10 Medium, 8 Low, and the 4 Medium ones that the author had already deferred.
- **Order of work:** 41 checks with limits and predictions were pushed in `2948fc4` before the first probe, the test suite in `ca15424` before the locked run. IDs such as B7 are rows of [the plan](REAUDIT_V042_PLAN.md). Words such as *main*, *early*, *bridged* and *full number* are explained there.
- **Who:** code by another AI agent (Antigravity), audit by a Claude agent (Claude Opus 5.6). No human has reviewed either.
- **Everything is synthetic.** No camera was opened and no image was built. No reviewed file changed.

## 1. What to do

1. Merge `origin/main` into the candidate. Only `docs/mac-camera-preflight.md` conflicts, because both sides added text at its end. Keep both parts.
2. Wait for the audit of the noise check and settle its result. Merging without it puts both problems of section 2 on main. In return it replaces a rule that shows false numbers in over 80% of sessions with smoothed noise. That trade is the owner's to make. My plan says wait.
3. Run both gates from section 9, then fast-forward, if main has not moved again.
4. Before an image is built, close section 3 and raise the version.

## 2. Where the new noise check is worse than main

On noise it is a large step forward. It shows full numbers in 0 of 100 sessions of plain noise, where main shows false ones in 30. The two points below go the other way. My plan rated both as conditions, since the first needs an unusual light and the second shows no wrong number. The plan of the second audit would block on both.

### 2.1 Light with more green is read as a pulse (X3)

A lamp that pulses evenly and holds 30% more green passes the new check. Main refuses more of it. Sessions with a false number, of 60 each:

| | Candidate | Main |
|---|---:|---:|
| Photo, strong light (0.8 to 3%) | 15 | 0 |
| Photo, weak light (0.15 to 0.6%) | 60 | 36 |
| Live face, strong light | 8 | 0 |
| Live face, weak light | 9 | 5 |

Most of these are full numbers without any mark. The new check does refuse ordinary lamps. It takes a light that is tilted to green and pulses 55 to 165 times a minute, such as an LED strip or a screen.

**Where:** `macpulse/features.py:428-434`. Three face regions alone cannot tell such light from a pulse. The web app also looks at the wall behind the face. The Mac app does not.

### 2.2 Darker skin gets fewer numbers (X4b, X4d)

Share of seconds with a full number, on the candidate's own simulated faces. The first figure is the locked run, the second a repeat on fresh seeds, 120 sessions each:

| Skin tone | Candidate | Main |
|---|---:|---:|
| I and II | 92%, 90% | 83%, 80% |
| III and IV | 87%, 76% | 85%, 84% |
| V and VI | **67%, 73%** | 82%, 82% |
| V and VI, with the sensor noise of the other tones | **21%, 30%** | 86%, 79% |

- The gap between light and dark skin is 25 points, and 17 on fresh seeds (95% interval 10 to 25). On main it is about 0. The project's own limit is 15 (`bench/README.md`, gate G4).
- The author's generator gives dark skin about half the sensor noise of the other tones (`test_pos_noise_guard.py:218`). With equal noise the gap is 60 points or more.
- Main pays for its numbers: 41 of about 4,150 in the last row were wrong. The candidate showed no wrong one.
- **My own faces from the first audit do not show this.** There the candidate reads tone VI in 83% of seconds against 92%, or with more noise in 50% against 20%. So the direction depends on the simulation, and only recordings of people can settle it.
- The record of `04641c2` says that wrong readings on dark skin fell from 54 to 0 of 200. That is true. It does not say that right readings fell from 36 to 0.

Restless faces lose too: 73% of seconds instead of 98%. Faces that sway with the breath gain: 84% instead of 54%.

## 3. Medium: fix before an image is built

Of the ten Medium findings, seven have a repair that I tried and B8 has one that I only name. The two in section 2 need a decision about the noise check first.

| ID | What happens | Fix |
|---|---|---|
| **X1b, X2b, R4** | Early and bridged numbers never pass the new noise check. See 3.1 | Give them the same checks (tried) |
| **B3** | Someone walks past behind the user. 30 s later the user, long alone, leans by 10 cm or looks away for a second. The app stops with "Multiple faces detected", in 79 of 80 sessions. On main the passer-by already stops it | Forget a second face after 10 s, `capture.py:302` and `:346` (tried) |
| **B7** | The picture freezes for about a second while the user leaves. The app forgets the second face and measures the person behind: 37 of 40 sessions, first number 12 s after the user left | Keep that memory in `reset()`, `capture.py:199` (tried) |
| **B5** | Two people about 1.4 m away sit in front of the camera. The app says "Waiting for a face" and the camera stays on. Main stops at once | Count `no_eligible_primary` with two faces as several people, `capture.py:343` (tried) |
| **B8** | A bystander who is found only after the user has gone is measured, 40 of 40. Main does the same, but after 20 s instead of 11 (measured) | Boxes alone cannot tell. Ask for a new Start when a different face appears after a longer absence. Not tried |
| **X15** | Stop kills the worker after 350 ms. With a camera that needs 0.5 s to stop, Center Stage stays off for MirrXor | Restore it before `stopRunning()`, `Camera.swift:127-130` (tried) |
| **X8** | Lag alignment averages over two people. After A comes B with 108 BPM, but A's Watch still sends 72. All 40 windows of B are paired with it. The app does not call it yet | Stop at a new `identity_epoch`, `lag_align_v3.py:1510` (tried) |
| **X11, X23** | Only with `MIRRXOR_VISION_ROI=1`. If the larger of two people is turned away, the app says "Waiting for a face". And 98% of the sampled forehead lies on the eyebrows and eyes, against 12% with the switch off, because Apple's face box starts 17% lower | Count Vision's faces as well, and convert its box, `capture.py:92` and `:259` (tried on a drawn face) |
| **F5, W8, P3, P7** | Deferred by the author, unchanged: a quick swap keeps the old number for 3 to 8 s, version 0.4.1, no check on consenting people | As in the first report |

### 3.1 Two of three ways to a number skip the new check

Sessions without a pulse that show a number:

| | Candidate | Its new 20 s check alone | Main |
|---|---:|---:|---:|
| Noise with a rhythm, of 60 | 40 | 13 | 60 |
| Pulsing lamps, of 60 | 13 | 0 | 32 |
| Phase jumps, of 100 | 18 | 1 | 58 |
| Still photo with regular video keyframes, of 100 | 42 | 29 | 60 |

The candidate is better than main in every row, so this does not block the merge. The old gate does not show it, because rows W2 and W3 compare with the 20 s rule, which has changed, and gate 1 does not demand them.

**Fix (tried):** early and bridged windows also pass the colour, phase and rival checks of `estimate_pos`. On fresh seeds, lamps fell from 5 to 0 of 40 sessions, rhythm from 26 to 14 of 40, phase jumps from 10 to 7 of 50 and keyframes from 19 to 13 of 50, as many as with the 20 s check alone. Live faces kept every early number, 98 of 120 before and after. Switching short windows off (`capture.py:476`) closes this, W8 and P7 at once.

## 4. Low

- **X6:** `stale_chroma` used to mean a frozen picture. The new check uses it for the wrong colour, so the last number vanishes during a normal dip (`features.py:434`, `app.py:25`).
- **X16:** after macOS drops the frame-rate lock the status still says `is_locked`. According to Apple's header the duration then returns to its default, which is a valid value (`CameraISPGuard.swift:751`).
- The regression test for the headline leak, `test_pure_noise_with_slow_sway_zero_false_accepts`, passes with main's old rule too. The original generator from `be95f65` does show the leak: main 56 of 200 windows, candidate 0.
- `Build.command` runs neither `test_pos_noise_guard` nor `test_icon`.
- The old gate leaves out `VisionFaceROI.swift`, and its six sessions are too few for W3. With 24 sessions W3 is open, 7 against 0.
- 15 new lines in `docs/mac-camera-preflight.md` name a local disk of the owner. The repository is public, and main already has 8 such lines.
- Version 0.4.1 stands in five Mac files and three web files. Raising the Mac files breaks one test, `test_specs_and_build_scripts_wire_isp_guard_and_preserve_041`.
- As in the first report: the library exports two functions that the app never uses (`S6`), and a 12 s clip in a loop shows three early numbers (`W14`).

## 5. Reproduction

| ID | Check | Result |
|---|---|---|
| R1 | Suite file, `webapp/`, `bench/`, ancestry, all 18 authors and committers, no secrets | As claimed. **`origin/main` has moved** |
| R2 | `MAC_V042_AUDIT_GATE=1` on Python 3.13, which the app ships. Earlier runs used 3.12 | 50 tests, 0 failures, 2 skipped on purpose |
| R3 | The same with one repair taken out | 6 of 6 noticed by the matching row |
| R4 | `MAC_V042_AUDIT_GATE=2` | W2 open, and W3 in the full table, besides the four deferred rows |
| R5 | Type check of three Swift files, macOS 15 and this Mac, warnings as errors | Exit 0, twice |
| R6 | `portability`, `test_icon`, `test_pos_noise_guard`, `test_fixtures` | 0 errors, 0 warnings, 20 tests pass |
| R7 | Every test module alone, under `offline.sb` where possible | 316 tests, 0 failures, 3 skipped without private weights |
| R8 | The test line of `Build.command` in one process | 281 tests, 0 failures |
| – | Merged with `0d17bbd` in a scratch copy: R2, R6, R8, the tests of main's new modules, and my rows on people, traces, the private model and packaging | 0 failures |

## 6. The seven old blockers by new routes

| Old blocker | What I tried | Result |
|---|---|---|
| S1, USB cameras | 20 lists of rates, from 23.976 to 240, also with the frame-rate lock of macOS 26 (B1) | 40 of 40 open. Apple's own setter takes every chosen duration |
| F1, leaning | 300 scripts of one person alone (B2) | Never blamed. A number is back within 22 s every time |
| F2, two at the start | 200 starts, the second face found only part of the time (B4) | 200 stop within 5 s |
| F3, bystander | 200 scripts with a face that flickers in and out (B6) | 0 measured |
| L1 and L2, coverage | 200 random sessions with restarts, freezes and new locks (B9) | All add up |
| W1, smoothed noise | 200 new sessions, and 200 with a disturbance (B10, B11) | A number in 0.1% of judged windows. Main is fooled in 167 and 40 of 200 sessions |

## 7. What else held

- **Numbers:** 0 of 8,493 were over 10 BPM off on the candidate's own faces. All were within 2 BPM at 23.976, 25, 29.97 and 59.94 frames per second and with uneven timing.
- **Lag alignment:** adding early and bridged windows changed none of 19,662 pairs in 300 traces. The app itself never exports this alignment, so 0.4.2 should not advertise it.
- **Vision switch:** off means off. A trap library was never loaded and all 750 messages were identical. Loading the larger library costs 2 ms and 2 MB.
- **Vision switched on:** 3,000 pictures through Apple's Vision grew memory by 8 MB, without an error.
- **Private model:** all 24 functions and constants, 300 windows and 40 sessions are the same as on main, bit for bit. Behind the face lock it reads the same numbers, one second later.
- **Swift:** 13 kinds of trouble, 1,000 open and close cycles (3.4 MB), 200,000 questions from a second thread and 390 damaged calls to the Vision functions. No crash, nothing written past a limit. A width near 2^62 does crash, but no caller can send it.
- **Release library:** the exact lines of both build scripts give arm64, macOS 15.0 and system libraries only. The public self-check passes: "Experimental local POS OK (90 BPM synthetic, Link iPhone and TLS ready, camera closed)".
- **Packaging:** the icon has all ten sizes and the merged emblem. `offline.sb` is the audited file. The public app imports only allowed modules. The two web test files that use `macpulse` pass.

## 8. Predictions that were wrong

| Row | Expected | Found |
|---|---|---|
| R1 | Holds | Main moved |
| B11 | Fails, 2 to 8% | Holds, 0.1% |
| X2b, X3 | Over 60 points | 45 and 22 points, and 7 to 40 |
| X4c | Early numbers rare on dark skin | Holds. 82% of light and 74% of dark sessions have one |
| X10 | Memory grows | Holds, 8 MB |
| Verdict | CONDITIONAL-GO | HOLD, because main moved |

I had not expected the keyframe photos (X1b) or the forehead on the eyebrows (X23).

**Changes after the locked run:** X4d and X23 were added later and marked. Four tests were corrected without changing a result: X12 now compares constants too, B6 and X6 rejected correct repairs, and the gate uses more sessions. Two single-threaded processes ran side by side, not one as planned.

**Limits of my rows.** I broke the candidate on purpose in 24 places, and 20 were noticed at once. X12 missed a changed constant and was repaired. X7 missed two, because early windows are excluded in three layers and it takes the loss of all three. B10 would not notice the old limit of 0.35, which still gives only 0.45%. The old row W1 does.

## 9. How to repeat this

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 QT_QPA_PLATFORM=offscreen
python -m unittest mac_app.test_v042_reaudit                              # 32 tests, about 3 min, passes on de91a09
MAC_V042_AUDIT_GATE=1   python -m unittest mac_app.test_v042_audit        # the first audit's blockers
MAC_V042_REAUDIT_GATE=1 python -m unittest mac_app.test_v042_reaudit      # this audit's blockers, larger samples, use qex
MAC_V042_REAUDIT_GATE=2 python -m unittest mac_app.test_v042_reaudit      # also the conditions of sections 2 and 3
python -m mac_app.test_v042_reaudit B7 X2 X3                              # full tables of these rows
```

**Only a camera or people can show:** how often dark skin really loses its number, whether a real camera sends keyframes that pulse, how long Stop takes, where Apple's face box sits on real faces, and MirrXor with a real Logitech C920.

## 10. The repairs I tried

They close B3, B5, B7, X1b, X2b, X6, X8, X11, X15, X16 and X23 in a scratch copy. There gate 2 passes, except for X3, X4b and X4d. These repairs do not touch those three, which need a decision about the noise check. The old gate still passes. They are a proof that small changes suffice, not a finished patch. This copy switches short windows off, so three of the candidate's own tests that demand early numbers fail. The better repair of 3.1 was only tried on its own.

<details><summary>28 added and 15 removed lines</summary>

```diff
--- a/mac_app/Camera.swift
+++ b/mac_app/Camera.swift
@@ -125,5 +125,2 @@
         }
-        if session.isRunning {
-            session.stopRunning()
-        }
         ispLock.lock()
@@ -131,2 +128,5 @@
         ispLock.unlock()
+        if session.isRunning {
+            session.stopRunning()
+        }
         session.beginConfiguration()
--- a/mac_app/CameraISPGuard.swift
+++ b/mac_app/CameraISPGuard.swift
@@ -672,2 +672,3 @@
     private var cfrAppliedByGuard = false
+    private var appliedDuration = CMTime.invalid
     private var lastCFRResult: CFRLockResult?
@@ -750,4 +751,4 @@
                 && guardedInput?.activeLockedVideoFrameDuration.isValid == true
-            let minMaxStillLocked = device.activeVideoMinFrameDuration.isValid
-                && device.activeVideoMaxFrameDuration.isValid
+            let minMaxStillLocked = CMTimeCompare(device.activeVideoMinFrameDuration, appliedDuration) == 0
+                && CMTimeCompare(device.activeVideoMaxFrameDuration, appliedDuration) == 0
             if !inputStillLocked && !minMaxStillLocked {
@@ -905,2 +906,3 @@
         var clearedAutoVFR = false
+        appliedDuration = targetDuration
 
--- a/mac_app/capture.py
+++ b/mac_app/capture.py
@@ -91,3 +91,3 @@
             FaceDetection(
-                box=Box(x=x, y=y, w=w, h=h),
+                box=Box(x=x - 0.075 * w / 0.85, y=y - 0.17 * h / 0.85, w=w / 0.85, h=h / 0.85),
                 confidence=float(cand["confidence"]),
@@ -132,2 +132,3 @@
     DETECT_INTERVAL_S = 0.24
+    SECOND_FACE_MEMORY_S = 10.0
 
@@ -154,3 +155,3 @@
         self._last_detect_count = 0
-        self._seen_second_face = False
+        self._second_face_t = None
 
@@ -198,3 +199,2 @@
         self._last_detect_count = 0
-        self._seen_second_face = False
         self._reset_vision_provider()
@@ -271,3 +271,3 @@
             self._last_detect_count = 0
-            self._seen_second_face = False
+            self._second_face_t = None
             self._reset_vision_provider()
@@ -299,5 +299,5 @@
         if is_tick:
-            self._last_detect_count = len(detections)
+            self._last_detect_count = max(len(detections), int((self.last_vision_telemetry or {}).get("candidate_count", 0)))
             if self._last_detect_count > 1:
-                self._seen_second_face = True
+                self._second_face_t = t
 
@@ -342,6 +342,7 @@
             and out.lock_state == LockState.UNLOCKED.value
-            and is_multi_face_acquisition_reason(out.reason)
+            and (is_multi_face_acquisition_reason(out.reason) or out.reason.endswith("no_eligible_primary"))
         )
         bystander_risk = (
-            self._seen_second_face
+            self._second_face_t is not None
+            and t - self._second_face_t <= self.SECOND_FACE_MEMORY_S
             and self._last_detect_count > 0
@@ -475,3 +476,3 @@
         wall_clock=time.time, mono_clock=time.monotonic, face_lock=True,
-        short_window_pos=True, vision_roi=None, vision_roi_provider=None):
+        short_window_pos=False, vision_roi=None, vision_roi_provider=None):
     try:
--- a/mac_app/comparison.py
+++ b/mac_app/comparison.py
@@ -119,2 +119,3 @@
             "green_ac_10hz": (w.signal if w.signal and len(w.signal) == 200 else None),
+            "identity_epoch": w.identity_epoch,
         }
--- a/mac_app/lag_align_v3.py
+++ b/mac_app/lag_align_v3.py
@@ -1566,2 +1566,3 @@
     accepted_errors: List[float] = []
+    first_epoch: Optional[int] = None
 
@@ -1603,2 +1604,10 @@
             continue
+
+        # A new face-lock epoch may be another person, and the reference stays with the first one.
+        epoch = win.get("identity_epoch")
+        if epoch is not None:
+            first_epoch = epoch if first_epoch is None else first_epoch
+            if epoch != first_epoch:
+                _reject(start_s, end_s, "new_identity_epoch")
+                continue
 
--- a/macpulse/features.py
+++ b/macpulse/features.py
@@ -433,3 +433,3 @@
     ):
-        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["stale_chroma"]), scores
+        return dict(bpm=None, pos_bpm=None, quality=quality, reasons=["pos_disagreement"]), scores
 
```

</details>
