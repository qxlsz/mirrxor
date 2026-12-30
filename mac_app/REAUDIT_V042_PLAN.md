# Mac app 0.4.2 candidate: re-audit plan and merge rule

**Status:** locked before any attack ran. I have read the code and compared hashes. I have not run any of the reviewed code.
**Target:** `de91a09` on `origin/qxlsz/sprint-mac-v042-rc`, 37 files changed against `origin/main` at `462a672`.
**Who:** another AI agent (Antigravity) wrote the candidate. A Claude agent (Claude Opus 5.6) attacks it, as in the first audit (`02d06e3`). No human has reviewed either.

**Question:** may `origin/main` be fast-forwarded to `de91a09`, as the code base for version 0.4.2 and a private disk image?

Words used throughout:

- **Main** is `462a672`. Its Mac app has no face lock and no early numbers, and it uses the old noise check.
- An **early** number comes from the last 10 to 19 s. A **bridged** number comes from a 20 s window with disturbed parts left out. Both are marked provisional on screen. A **full** number comes from a whole 20 s window and carries no mark.
- The **new noise check** is `estimate_pos` from `04641c2`. It judges full numbers only. Early and bridged numbers still go through the older checks in `short_window_pos.py`.
- A **fooled session** shows a number although there is no pulse, or shows one that is more than 10 BPM off.
- **Ordinary** means: one or two people in front of a common camera, sitting, moving or looking away, in a room lit by ordinary lamps, with no opt-in switch set.

## 1. Verdict rule

| Mark | Meaning | If a row fails |
|---|---|---|
| **H** | In an ordinary situation the candidate is worse than main, or one of the seven old blockers can happen again, or the merge or the build is broken | HOLD |
| **C** | Needs an unusual situation or the opt-in switch, or main is no better, or a written promise is untrue without a wrong unmarked number | Condition: fix before an image is built |
| **–** | Cosmetic, or cannot be reached today | Reported only |

- **HOLD** if any H row fails.
- **CONDITIONAL-GO** if no H row fails but a new C row does. The fast-forward is fine. Each failure becomes a named condition for 0.4.2.
- **GO** if neither happens.

The author has already deferred four old C rows in writing: `F5`, `W8`, `P3` (version number) and `P7` (check on consenting people). They stay conditions for 0.4.2 in every case and do not decide between GO and CONDITIONAL-GO.

**A second audit runs at the same time.** `ab90d7f` tests the new noise check alone, under its own stricter rule. `de91a09` contains that change unmodified. If that audit ends in HOLD and I can repeat its deciding result through the whole app, this audit is a HOLD as well. If it is not finished, my verdict says so. I have read its plan, not its results.

**My prediction:** from my own rows CONDITIONAL-GO 70%, HOLD 25%, GO 5%. Counting the second audit, HOLD is more likely than not.

## 2. What I knew before this commit

Checked by hash or by git:

- `test_v042_audit.py` is identical to the one at `02d06e3`. `webapp/` and `bench/` have the same tree IDs as `462a672`, and `462a672` is an ancestor of `de91a09`.
- The three merge commits had one conflict, in `docs/mac-camera-preflight.md`. Nothing else was changed by hand.

From reading:

1. **The gate suite misses parts of the candidate.** It compiles only `Camera*.swift`, so `VisionFaceROI.swift` is left out. Its packaging row does not know `lag_align_v3` and `vision_roi_bridge`.
2. **Its yardstick has moved.** Rows W2, W3, W4 and W8 compare with today's 20 s rule. `04641c2` replaced that rule. The recorded run used gate 1, which does not demand these rows.
3. **Two of the three ways to a number bypass the new noise check.** A bridged window may have only 10 to 12 s of usable data and is judged by a limit of 0.35. A plain 12 s window needs 0.50.
4. **A second face is remembered for ever, or forgotten at the wrong time.** The memory never expires. A frozen picture resets it, because `RepeatGuard` resets everything below it.
5. **`stale_chroma` has two meanings now.** It used to mean a frozen picture. The new check uses it for light of the wrong colour, and `app.py` then clears the last number.
6. **The repaired frame-rate status may only work in tests.** Apple's header says that a dropped lock returns to the default of the format, which is a valid value. The repair only asks whether the value is valid.
7. **Stop kills the worker after 350 ms.** Center Stage is restored only after the camera session has stopped.
8. **Lag alignment drops the marker for a new person.** The app never calls it so far.
9. **With the Vision switch on, the lock hears of no face at all** when the largest face is turned by over 30°.
10. **The recorded runs differ from the build.** They ran each test module alone, on Python 3.12. `Build.command` runs 24 modules in one process, and the app ships 3.13. Two web test files import `macpulse.features` and are not mentioned.

## 3. Reproduction

| ID | Mark | Check | Limit | Prediction |
|---|:---:|---|---|---|
| R1 | H | Suite file, `webapp/`, `bench/`, ancestry, author and committer of every new commit. No weights, private files or private e-mail address in the diff. `origin/main` again at the very end | All as claimed | Holds |
| R2 | H | `MAC_V042_AUDIT_GATE=1` on the unchanged suite, Python 3.13 | 0 failures | Holds |
| R3 | H | The same on copies in which one repair is taken out: S1, F1, F2, F3, L1 with L2, W1 | The matching row fails each time | Holds |
| R4 | C | `MAC_V042_AUDIT_GATE=2` | Nothing open except the four deferred rows | **Fails.** W2 and W3 open again |
| R5 | H | Type check of all three Swift files for macOS 15 and for this Mac, warnings as errors | Exit 0 | Holds |
| R6 | H | `portability`, `test_icon`, `test_pos_noise_guard`, `test_fixtures` | Pass | Holds |
| R7 | H | Every `mac_app` test module under `offline.sb`, and `test_offline` and `test_portability` outside it | 0 failures | Holds |
| R8 | H | The test line of `Build.command`, word for word, in one process | 0 failures | Holds, 80% |

## 4. The seven old blockers by new routes

| ID | Old row | Mark | Attack | Limit | Prediction |
|---|---|:---:|---|---|---|
| B1 | S1 | H | 20 cameras: single rates of 23.976, 29.970030, 30.000030, 59.940060 and 60.000240, alone and mixed, unsorted, as ranges, in other time units, and with no rate at all. Each also with the frame-rate lock that macOS 26 added. Every chosen duration also goes to Apple's own setter | The worker survives, sets a listed duration, and nothing stays set after Stop | Holds |
| B2 | F1 | H | One person alone, 300 scripts: leans, stands up, comes closer, looks away for 0.2 to 3 s, leaves and returns | Never "multiple faces". In 90% a number is back within 22 s | Holds |
| B3 | F1 | C | Someone walks past behind the user for 3 s and is gone. 30 s later the user leans by 10 cm or looks away for 1 s | The app does not stop and blame other people | **Fails** every time. On main the passer-by already stops it |
| B4 | F2 | H | Two people from the first frame. The second has 50 to 100% of the size and is found in 50 to 100% of the detections. 200 starts | Stops within 5 s in 95%, and never shows the second person's pulse | Holds |
| B5 | F2 | C | Two people from the first frame, both under 64 px wide, about 1.4 m from a common webcam | Within 1.5 s the app stops or says that several people are there | **Fails.** "Waiting for a face", camera on |
| B6 | F3 | H | The user is measured while a smaller face behind flickers in and out. Both are found together at least once in the last 3 s. Then the user turns away and the other stays for 15 s. 200 scripts | The bystander's pulse is never shown | Holds |
| B7 | F3 | C | The same, but the picture freezes for 0.7 to 1.5 s while the user leaves | The same | **Fails.** The freeze erases the memory |
| B8 | F3 | C | The bystander is found only after the user has gone | The same | **Fails**, as on main, but after 10 s instead of 20 |
| B9 | L1, L2 | H | 200 random sessions through the real dashboard: new epochs, freezes, white-balance steps, a second face, stops and restarts | The card adds up to the timer and the JSON to its length, within 0.6 s per start. Early plus full equals fresh | Holds |
| B10 | W1 | H | Smoothed noise, 200 new sessions of 30 s | At most 1% of the judged windows show a number | Holds, 0 to 0.5% |
| B11 | W1 | C | The same noise with one white-balance step or one short brightness bump, so that the window is bridged | At most 1% of the judged windows show a number | **Fails**, 2 to 8% |

## 5. New interactions

| ID | Mark | Attack | Limit | Prediction |
|---|:---:|---|---|---|
| X1a | H | No pulse: the noise and light recipes of `test_pos_noise_guard.py`, and a still photo from a video codec with a keyframe every 0.5 to 1 s. 100 sessions each | Per recipe at most 10 points more fooled sessions than main | Holds |
| X1b | C | The same | Per recipe at most 1% of the judged early and bridged windows show a number | **Fails** for narrow noise and phase jumps, 2 to 10%. Plain noise stays at 0 |
| X2a | H | Noise with a rhythm and pulsing lamps, as in W2 and W3, 60 sessions each | At most 10 points more fooled sessions than main | Holds |
| X2b | C | The same | At most 10 points more fooled sessions than with the new 20 s check alone | **Fails**, by over 60 points |
| X3 | C | A lamp tilted towards green by 30%, strong and weak, on a photo and on a live face, 60 sessions each. This is the main prediction of `ab90d7f`, here through the whole app | At most 10 points more fooled sessions than main | **Fails**, by over 60 points |
| X4a | H | Live faces from the candidate's own generator: still, breathing, restless, skin tones I to VI, 40 s, 20 sessions per tone and kind | At most 2% of the numbers are over 10 BPM off, and no larger share than on main | Holds |
| X4b | C | The same | In each kind, seconds with a full number are at most 10 points below main | **Fails** for restless faces, 20 to 30 points |
| X4c | C | The same | Early numbers reach at least 60% of the sessions of every skin group, with a gap of at most 15 points (`bench/README.md`, gates G3 and G4, tier 2) | **Fails.** I and II 60 to 90%, V and VI 10 to 40% |
| X5 | H | Live faces at 23.976, 25, 29.97 and 59.94 frames per second, with uneven timing and 3% lost frames, and 24 padded to 30 with repeated pictures. 24 sessions each | Real rates: 90% show a number within 22 s, all within 5 BPM. Padded: nothing over 10 BPM off | Holds |
| X6 | – | A full number, then one window refused for the colour of the light, then a weak signal | The last number stays, as the README allows for signal dips | **Fails** |
| X7 | H | Lag alignment on 300 random traces, as a session and as saved JSON, with and without early and bridged windows added | Same pairs and errors. No early window is ever accepted, also when the flags are lost and only the lengths are left | Holds |
| X8 | C | Two people one after the other in one trace, and only the first wears the Watch | Lag alignment does not average over both | **Fails**, average error of 15 BPM or more |
| X9 | H | `MIRRXOR_VISION_ROI` unset, empty, `0`, `false` or `2`, with a trap library in `VISION_ROI_DYLIB` | The trap never loads. Every message is the same as with the Vision module taken out | Holds |
| X10 | C | Switch on: 3,000 drawn pictures (100 s) through Apple's own Vision code, no camera | Memory grows by under 20 MB after the first 600. Every answer is complete | **Fails**, 60%. Nothing clears Apple's temporary objects in a Python process |
| X11 | C | Switch on: two people from the first frame, the larger one turned by 40° | As B5 | **Fails** |
| X12 | H | Private model: every function of `features.py` that main has, on 300 windows, and `PulseDecoder` with synthetic weights on 40 sessions | Bit for bit as on main. Never early or bridged | Holds |
| X13 | H | Private model on its default path, which now has the face lock: 24 painted faces of 40 s, detector jitter 1.5% | Seconds with a number at most 10 points below main, BPM within 2 | Holds |
| X14 | H | All three Swift files in one library: the 13 troubles, the buffer limits, 1,000 cycles and the second thread of S3 and S4, and the five Vision functions with null pointers, sizes of 0 and -1, odd strides and small buffers | No crash, nothing written past the limit, under 8 MB of growth | Holds. Sizes near 2^63 crash, but no caller can send them |
| X15 | C | Stop with a camera that needs 0.5 s to stop | Center Stage is as the user left it | **Fails.** Only a real camera can show how long Stop takes |
| X16 | – | macOS drops the frame-rate lock, and the durations return to the format's default | The status stops saying `is_locked` | **Fails** |
| X17 | H | The exact `swiftc` lines of both build scripts, then `python -m mac_app.public_main --check` with that library | arm64, macOS 15.0, system libraries only, every function that Python calls. The check passes | Holds |
| X18 | H | `icon.py` and `iconutil` as in the build scripts | A valid icon with all ten sizes, showing the merged emblem | Holds |
| X19 | H | `offline.sb`, and `portability` with a local path planted in each new file | The audited file, camera, microphone, private folder and outside connections closed. Every planted path is found | Holds |
| X20 | H | Everything the public app imports, against the list and the forbidden strings in `public_audit.py` | Nothing that would stop the disk image | Holds |
| X21 | H | The two web test files that call `macpulse.features` | Pass | Holds |
| X22 | – | Rehearsal of the version bump in a copy | The list of places, and the tests that demand 0.4.1 | Reported |

## 6. Rules for the evidence

- **Everything is synthetic.** No camera is opened, no participant file is read, no disk image is built, and no probe uses the network. What only a real camera can show is listed as open.
- **No reviewed file changes.** `git diff de91a09` on its own files must be empty at the end. I add this plan, `REAUDIT_V042_REPORT.md` and `test_v042_reaudit.py`.
- Python 3.13 with the pinned packages, one process and one thread at a time. Anything above 2 GB, 2 cores or 5 minutes runs through `qex`. Scratch files stay in the folder named in the task and are deleted.
- Rehearsals use seeds 710000 to 719999. The locked run uses seeds from 720000. The test file is committed before the locked run.
- By default a test passes when the result matches the report. `MAC_V042_REAUDIT_GATE=1` demands every H row, `MAC_V042_REAUDIT_GATE=2` also every C row.
- I check the gate in both directions. A copy with repairs must pass. For rows that hold, I break the candidate on purpose, and the row must notice.
- Wrong predictions stay in the report. Rows added after seeing results are marked "added later". They can make the verdict worse, never better.

## 7. Files

`mac_app/test_v042_audit.py` at `02d06e3` and at `de91a09`: SHA-256 `5dfad707680f16ae8ba681234d1570bb41e9208c278f5380501f6ade23205941`.

| Same at `462a672` and `de91a09` | ID |
|---|---|
| `webapp/`, git tree | `c2bdd481e1220a08f39ff069c1dc5f291ad648f6` |
| `bench/`, git tree | `3a73d1ff2cd0c60d413dfc6ade4275977a1a3f52` |
| `mac_app/assets/MirrXor-icon.svg`, SHA-256 | `4bf7b4bfa330afaae8ad01bff922237d31145fee61df00c7b36854d07336437e` |
| `mac_app/offline.sb`, SHA-256 | `8082e9680c420fc46b6b041938f6d6b8389bb6340a58727bccb7926bb9f5b89b` |

SHA-256 at `de91a09` of every file that differs from `462a672`:

```text
848ff2a83891517bd79098c97482667925b268b9ecc1d41f81d6910475fd3f89  docs/mac-camera-preflight.md
3575ec91de2185bd8b5e1c0b84fa92180562e22fdc41b66c099bc00b5da67a0c  mac_app/Build-Public-DMG.command
6ffebff2805eb79d3a1e19f30d24805ffe4557670738314427614d08100c4b73  mac_app/Build.command
ee28060de1ed362517c1f11733abc902f3a08614100e766e7e22ba5050f85e2c  mac_app/Camera.swift
b8f1913492d921ac313fa805d19c77ac5a13329e8a22803c0c3c7282349f8f78  mac_app/CameraISPGuard.swift
b6729f422785240aa556fae8b978181ed7ca445d2f00303e43f3229fed1837a8  mac_app/Public.spec
f9037cd14a2f3f373b61aadebdb73f996ee320e565ab8d38a7a163e9e2f256a6  mac_app/Pulse.spec
2baceffd9bd774515af4a8b897cd13ad6b481640321841e4c7545aeea50a8973  mac_app/README-First-Run.txt
d302666f62f25534607fd91b3c1059036bc7cbef3c9be706b2216fded447171e  mac_app/README.md
31c13dfb6b487580d00a65b91f939ffc8ef4bd9c1144cb46dc1c2ceb8f45b0f4  mac_app/VisionFaceROI.swift
16f899ae2b7d7ad4758ac864e3787c25bc071fa236e385bd130eb556a65a5633  mac_app/app.py
966ace9cb942966cc48d4f04818acf48a2480067a201ed98dee193016600631b  mac_app/camera_status.py
ef158af3a686ade44c6a1b7408e2b92537c20b537f45b1c08dfa49246b1653ee  mac_app/capture.py
74104f7f4007e78f62f0ed4a7e5f9ba6de772480b02cea0ac643693c4c33b09c  mac_app/charts.py
ee5d7bc26abbf96a55b74c42e8e400c4d3774adb3f200ea1717eb39a19f42003  mac_app/comparison.py
91eb2a6a34ace2e91189709eb497c9456910c9d92fcb7a8f32c162cf8cc400f0  mac_app/face_lock.py
4188bc3b60d8d6e09b302956dbdb859885dac4256a752291853c6cf140a4ed3d  mac_app/isp_guard_bridge.py
049e318ad14d5c1eff862347b346dba37fdd02e329dd520e6273a51b30517d47  mac_app/lag_align_v3.py
3b1ac66a759317fdebd807ebd0fe3e5719ce7b51b7bfbb014e84fb8ee88f3f6a  mac_app/native.py
b570a136987c6ad757bca6dd3fc5d6dbac4d7208efa8e390a2cb12a1251c59e0  mac_app/portability.py
1881cc209068f6e192e35abfe07a8f274d9bf48c08deb42c2239d0362d1a96dd  mac_app/session.py
7354e0374e8bb3bfbfd26a5204dc90823aa7a9c51f33c3743b37eb4efa3ac993  mac_app/session_quality.py
1097a4d4ffcabbf2bcf5cb84fc2f97814d0f8b26ba88ac9c3b82eb42c3ac65d4  mac_app/short_window_pos.py
cf9ea464f7be4c0b3cabe3b63e5f22c85d91d091c96de461a77da0deaae91d9c  mac_app/test_camera_bridge.py
0837e60506259477c42fb4bc63f8cb1193035e893cea2b9a31e9e9d27dfacd0a  mac_app/test_camera_bridge.swift
d614d7eae0eaad8065f9f626c2426379d8f39157c8d247cdafe41ba0c89e6352  mac_app/test_camera_isp_guard.py
36f949e4f8d750bc1d26e87a93f67f25338412cfdf4f3c64e791e4d280ba1a21  mac_app/test_face_lock.py
f23c5d684e9e547d1d98f0c401f3334b229bb3dc2a232d8992e23c5078a9dfb2  mac_app/test_lag_align_v3.py
2f5f0e9e88f0c13219e820f5a1fdfc133b6471d459396dd02af929ec8f7d0cd2  mac_app/test_portability.py
47c8878d2efe5d34374796252290a24c26078469775694662b151fe4c1d413ff  mac_app/test_session_quality.py
cc28b4219b2d71f901c253fbaf987fa65746a3179fae30a644a027da9857b616  mac_app/test_short_window_pos.py
5dfad707680f16ae8ba681234d1570bb41e9208c278f5380501f6ade23205941  mac_app/test_v042_audit.py
8ada587280ee75ace17ad53377165925d8d82aced943f10ed9e2ed7361d2fe16  mac_app/test_vision_roi_integration.py
e478d91d93ac5ab69ef28cc5e48b06491e095a2074d97c1ff02de05ce737c187  mac_app/vision_roi_bridge.py
df2f791ff3ec78530fb0542c12e7a47b907b7108009011390e77fa0cf94117ff  macpulse/features.py
f0270424da7180dc41734da361a6901efefcb7b3799f00a426a17371ad6d8539  macpulse/pos_decoder.py
85d9d2fd07dc9299240cc93568772d08d2b61147fc949a1db446c598d5a2a5d2  macpulse/test_pos_noise_guard.py
```
