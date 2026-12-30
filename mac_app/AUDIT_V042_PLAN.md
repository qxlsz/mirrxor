# Mac app 0.4.2 stack: attack plan and GO/HOLD gates

**Status:** locked before any probe ran. I have read the code. I have not run any of it on new input.
**Target:** `adadbb6..d8fefff`, branch `origin/qxlsz/sprint-mac-short-window-pos`, folder `mac_app/`.
**Branch:** `qxlsz/sprint-mac-v042-audit`.
**Who:** the stack was written by another AI agent (Antigravity). A Claude agent (Claude Opus 5.6) attacks it. No human has reviewed either.

The question is whether these three changes may go into `origin/main` and out to users as MirrXor 0.4.2:

1. `4f54e2b` **camera guard**: switches Center Stage off, fixes the frame rate, hints at Portrait and Studio Light.
2. `56220c1` **face lock**: follows one person, ignores small faces behind, resets when the person may have changed.
3. `d8fefff` **short windows**: a number after 10 s, windows with brief disturbances left out, a 5 s check after each disturbance.

Two words are used throughout. **Today** is the released path without the face lock and short windows, `capture.run(face_lock=False, short_window_pos=False)`. An **epoch** is one uninterrupted lock on one person, counted by `identity_epoch`.

## 1. Verdicts

Each layer gets its own verdict, so that a clean layer could ship alone. The release gets the worst one.

- **HOLD** if any row marked **H** fails.
- **CONDITIONAL-GO** if only rows marked **C** fail. Each failure becomes a named condition.
- **GO** if none fails.

| Severity | Row | Meaning |
|---|:---:|---|
| High | H | A wrong or unlabelled number can reach the screen, a pair or an export. Or someone is measured or filmed against the app's promise. Or a common camera or a common movement ends capture. Or an export states something false |
| Medium | C | Only under unusual conditions, or a written promise is broken without a wrong number |
| Low | none | Cannot be reached today, or cosmetic. Never changes a verdict |

## 2. What I knew before this commit

From reading only:

- **Frame rates.** The guard calls 30 fps supported if a range lies within 0.001 fps of it, and then sets exactly 1/30 s. The SDK header says that `setActiveVideoMinFrameDuration` raises `NSInvalidArgumentException` for a value outside the listed range. Swift cannot catch that. Real cameras list single rates such as 30.000030, for example a [MacBook Pro and a Logitech C920](https://bugzilla.mozilla.org/show_bug.cgi?id=1382433#c21). [SDL](https://github.com/libsdl-org/SDL/blob/main/src/camera/coremedia/SDL_camera_coremedia.m) snaps to the listed range because "the device only accepts durations inside the exact range", and [Firefox](https://bugzilla.mozilla.org/show_bug.cgi?id=1461871) crashed in the same setter.
- **Coverage.** Every new epoch calls `SessionQualityTracker.reset()`. A lock starts an epoch, so this happens at least once per session.
- **Multiple faces.** A single face that jumps gets the reason `unmatched_foreground_replacement`, which counts as several faces. Two equal faces at the start get the status `face`, which does not.
- **Tests in the stack.** One checks that coverage is wiped, as wanted behaviour. The Center Stage test leaves out the one value that would show that the user's switch is not restored.
- **Conditions of the source research.** `25bc13c` asks for a silent check in consented sessions "before it is on by default". The stack's own decision repeats this. `25bc13c` also reports that a newcomer with nearly the same skin inherits the old number in 8 of 8 sessions. The new module says that this never happens.

## 3. Swift, C interface and camera control

`Camera.swift` and `CameraISPGuard.swift` are compiled unchanged beside my own stand-ins, which raise where the SDK header says that the real classes raise. Every case runs in its own child process. No camera is touched.

| ID | Gate | Attack | Limit | Prediction |
|---|:---:|---|---|---|
| S1 | H | Open cameras that list (a) the single rates 30.000030, 24.000038, 20, 15.000015, 10, 7.500002 and 5, (b) only 29.970030, (c) only 60.000240, (d) 5 to 30.000030, (e) 1 to 30, and 15 to 30 | The worker survives and `pulse_open` returns 1 | **Fails** for a, b and c |
| S2 | C | Center Stage is on under user control. Open and close, twice | The switch is on again, with no forbidden write (criterion I1 of the stack) | **Fails**, it stays off |
| S3 | H | Permission denied, restricted, or denied at the prompt. Unknown camera, refused input, session that does not start. Unplugged, interrupted, suspended or failing while it runs, then close and reopen | No crash, the documented code, camera settings released after close | Holds |
| S4 | H | `pulse_isp_status` with 0, 1, one byte too few and exactly enough bytes, after close, with names that hold quotes, line breaks, emoji or 70,000 characters. 1,000 open and close cycles. A second thread that asks during 200 cycles | No crash, nothing written past the limit, a complete document or 0, less than 8 MB of growth | Holds |
| S5 | none | macOS drops the frame-rate lock after opening | The status stops saying `is_locked` | **Fails** |
| S6 | none | Functions exported by the release library | None that only tests use or that open system windows | **Fails**, two |
| S7 | H | Type check for macOS 15.0 with warnings as errors | Exit 0 | Holds |
| S8 | none | 5,000 damaged status documents into `isp_guard_bridge.py` | Never raises, never claims a hardware white-balance lock | **Fails**, `TypeError` if `severity` is a list |

## 4. Face lock

Boxes are scripted. The user is 160 × 190 px in a 640 × 480 frame. Detection runs at the app's own pace.

| ID | Gate | Attack | Limit | Prediction |
|---|:---:|---|---|---|
| F1 | H | One person leans sideways by 0.3, 0.5 or 0.8 box widths within 0.4 to 1.0 s, smooth start and stop, random timing, box jitter 1.5%. 60 leans each. Nobody else is ever in the picture | Never "multiple faces". That message stops the app | **Fails**: up to 12%, 35 to 60% and 55 to 85% |
| F2 | H | Two people from the first frame, the second as large or with half the area, 10 s | "Multiple faces" within 1 s, as today and as README step 5 promises | **Fails**: "Waiting for a face" for 10 s, camera on |
| F3 | H | The user, 72 BPM, is measured for 15 s with a smaller face behind, 90 px and 114 BPM. Then the user turns away | The bystander is never measured without a new Start | **Fails**: their number appears 11 to 13 s later |
| F4 | C | README step 5 says that a detected second face stops capture. Show a small one | Text and behaviour agree | **Fails** |
| F5 | C | Swap during a single missed detection. A has 72 BPM for 25 s, then B with 96 BPM in the same box, same skin or 8% redder. POS path and private model path | No number of A's rate from a window that ends more than 1 s after the swap. Today one missed detection clears the window | **Fails** for the same skin, 5 to 9 s on both paths. Holds for redder skin |
| F6 | H | 200 random scripts of 12 s: missed detections, jumps, second faces, size changes, cuts, gaps, uneven frame times | After every new epoch no older sample is left, no accepted window starts before it, reading IDs and epochs never go back | Holds |
| F7 | none | `reset()`, then an earlier timestamp | Starts again | **Fails** with `ValueError`. `capture.run` ends before it can happen |
| F8 | C | NaN, infinite, zero, negative, huge and out-of-frame boxes, and 500 boxes at once | No exception, no lock on a broken box | Holds |
| F9 | C | One steady face whose box starts 2% below the top edge, 10 s | It is measured, as today, or the app says what to change | **Fails**: "Waiting for a face" |
| F10 | none | Detector jitter of 2, 4, 6 and 8% of the box width on a still person, 10 × 60 s each | Reported | False stops start at 8% |

## 5. Short windows: decoys, disturbances and seat swaps

Each session is a stream of region colours at 30 fps through the shipped `POSDecoder` and `ShortWindowPOSGuard`. The decoder inside gives today's answer for the same frames, so both are compared on the same data.

My generator, not the stack's: skin (165, 122, 95) with region factors 0.90 to 1.08, a pulse of 0.07, 0.45 and 0.08% in R, G and B times 0.6 to 1.3, a rate that wanders by 1.5 BPM, independent noise of 0.25 levels, shared slow noise of 0.10. Seeds start at 42000. "A's number" means within 2.5 BPM of A's rate and more than 2.5 BPM from B's.

| ID | Gate | Attack | Limit | Prediction |
|---|:---:|---|---|---|
| W0 | validity | 24 live faces, 60 to 110 BPM, 30 s | At least 90% show a number by 14 s, all within 5 BPM. Otherwise W1 to W5 prove nothing | Holds |
| W1 | H | No pulse: white noise, noise smoothed over 5 to 9 frames and 30 to 70% shared between regions, a still photo with coding noise. 24 × 30 s each | At most 1% of judged windows per kind | Holds |
| W2 | C | No pulse, noise that swings at 55 to 130 per minute and keeps its rhythm for 0.7 to 2.2 s, 40 to 80% shared. 24 × 40 s | At most 10 points more fooled sessions than today | **Fails**, 15 to 35 points more |
| W3 | C | Photo under a lamp or screen that pulses at 0.9 to 2.2 Hz, 0.2 to 1.5% strong, tinted by up to 15%, uneven across the face. 24 × 40 s | Same | Holds, but the false number comes 10 s earlier |
| W4 | C | Live face, head sways at 0.25 to 1.2 Hz with overtones, 0.3 to 2% shading. 24 × 40 s. Wrong means over 10 BPM off | Same | Holds |
| W5 | H | Photo with one white-balance step of 3 to 10%, and photo with a step every 0.4 to 1.1 s. 24 × 30 s each | No accepted window | Holds |
| W6 | C | Heart rate rises or falls by 1 BPM per second for the first 20 s. 16 sessions | Early numbers within 5 BPM of the mean in their window and within 10 BPM of the current rate | Holds |
| W7 | H | Same box, no missed detection, skin visibly different (4 to 10% in R/G or B/G). B is 16 to 40 BPM away or a photo. Swap at 12 s, right after the early number, or at 25 s. 36 sessions | No number of A's from a window that ends more than 2 s after the swap | Holds |
| W8 | C | As W7, but B is 6 to 15 BPM away. 24 sessions | Not in more sessions than today | **Fails**, in at least 30% of sessions, 5 to 8 s after the swap |
| W9 | none | As W7, but the skin differs by less than 1%. 24 sessions | Seconds of A's number, against today | A swap at 12 s now shows A's number for 3 to 8 s. Today shows nothing before 20 s |
| W10 | H | All sessions above | Every number from a window under 20 s, or with parts left out, carries its flags | Holds |
| W11 | C | Processor time of one evaluation in the worst case, where 20, 16, 12 and 10 s are all tried | Four times the 99th percentile stays under 0.30 s. Four stands for a slower or busy Mac. A frame may be at most 0.55 s old | Holds narrowly, 60 to 75 ms |
| W12 | none | The same windows through the research code at `25bc13c` | Reported | At least 97% the same decision |
| W13 | C | Live faces with one to three glances or white-balance steps. 24 × 40 s | At most 2% of the added numbers are over 10 BPM off | Holds |
| W14 | none | A 12 s clip played in a loop | Reported | One to three early numbers. Today none |

## 6. Leaks into comparison, calibration and exports

| ID | Gate | Attack | Limit | Prediction |
|---|:---:|---|---|---|
| L1 | H | A normal session: 3 s until the first frame, 14 s measured, face gone for 4 s, 12 s measured, Stop | The Session card adds up to the session timer within 0.6 s (README, "Where the time went") and shows at least 3 s without a face | **Fails**: about 12 of 34 s are left, 0 s without a face |
| L2 | H | The same with Trace on | In the saved JSON the parts add up to `end_s - start_s` within 0.6 s | **Fails** |
| L3 | H | Early and bridged numbers against the relay, before and after the window, CSV after Stop, typed values, conflicting values, a later full window, the aged display, Personalize, the count of usable windows and the CSV export | None gets in | Holds |
| L4 | none | A 12 s reading that has lost its flags | Treated as early everywhere | **Fails** in `Session`. This decoder never sends one |
| L5 | C | Read the saved trace as its documentation describes it | The version number or the README says that an accepted window can now be 10 s long and provisional | **Fails** |
| L6 | C | A wears the Watch, leaves, and B sits down. The link stays on | Pairing stops, or the trace marks the change | **Fails**: B's camera numbers are paired with A's Watch. Today does the same, but does not know about the change |
| L7 | none | Personalize after a change of person | Paused in both builds. If it ever resumes, a new epoch pauses it | The first holds, the second **fails** |
| L8 | H | A unique camera name and ID | In no trace, CSV or summary | Holds |
| L9 | none | Studio Light stays on during a trace | The trace marks those windows | **Fails** |

## 7. Packaging, text and release

| ID | Gate | Check | Prediction |
|---|:---:|---|---|
| P1 | H | `mac_app.portability --source .` and the Swift type check are clean, on `d8fefff` and merged with `19f8449` | Holds |
| P2 | H | The merge with `19f8449` has no conflict. The icon script finds its artwork. The tests of the touched modules pass on the merged files | Holds |
| P3 | C | One version everywhere | **Fails.** Five places say 0.4.1. An image built from this commit would offer itself 0.4.2 forever |
| P4 | H | Both entry points reach the three new modules by import, nothing excluded is needed, no new package | Holds |
| P5 | H | No microphone, no new permission, `offline.sb` still closes camera and microphone | Holds |
| P6 | H | Personalize paused, name MirrXor, "Built by Blood", updates checked by SHA-256 | Holds |
| P7 | C | The check on consenting people that `25bc13c` and the stack ask for before short windows are on by default | **Fails.** None is recorded, and they are on |
| P8 | H | The stack's own tests pass under `offline.sb`, one module per process. Modules that need over 180 MB are not run, and are listed | Holds |
| P9 | none | README and first-run text describe the 10 s number | **Fails** |
| P10 | H | All files in section 9 keep their hashes | Holds |

## 8. Rules for the evidence

- **Everything is synthetic.** No camera, no faces, no participant files, no image build, no network in the probes. What only a real camera can show is listed as open.
- One process, one thread, under 180 MB. Python 3.12.16 with the pinned packages, because 3.13, which the app ships, is not installed on this Mac. Scratch files go to the folder named in the task and are deleted.
- `test_v042_audit.py` holds the generators, probes and tests. By default a test passes when the result matches the report. `MAC_V042_AUDIT_GATE=1` demands every H row, `MAC_V042_AUDIT_GATE=2` also every C row. I check the gate against a scratch copy with fixes, which must pass, and against the current code, which must fail.
- After the harness is frozen, everything runs once more, and the numbers in the report come from that run.
- Wrong predictions stay in the report. Probes added after seeing results are marked "added later". They can make a verdict worse, never better.

## 9. Reviewed files (SHA-256 at `d8fefff`)

Changed by the stack:

| File | SHA-256 |
|---|---|
| `Build-Public-DMG.command` | `ad91cba9bc48784f5bf0624eb7e5fd683280a92bbb1064dcb6dcd6863a06cb8a` |
| `Build.command` | `3746bb9fa890eafa9632189eb99a99ef80d1007b73bd4d60284507bff96454fc` |
| `Camera.swift` | `ee28060de1ed362517c1f11733abc902f3a08614100e766e7e22ba5050f85e2c` |
| `CameraISPGuard.swift` | `e11a10d59a1eb71f1ad28f95058702206692eeeeb0bfd62438bcd4b0340b5b86` |
| `Public.spec` | `b6729f422785240aa556fae8b978181ed7ca445d2f00303e43f3229fed1837a8` |
| `Pulse.spec` | `f9037cd14a2f3f373b61aadebdb73f996ee320e565ab8d38a7a163e9e2f256a6` |
| `app.py` | `b13209c216c90295ff5ad13e0a97dc39c413b3dfd764d2ccf28843e679afdadd` |
| `camera_status.py` | `d0fcc8347935a11c54fd000f7209076ca264398afdc4a2f308b45cb5cb887fee` |
| `capture.py` | `c5ebb26d7c070bb8b29b01d3bd3fdfa24f94da1917430fc8b54d5e51fddb8e42` |
| `charts.py` | `74104f7f4007e78f62f0ed4a7e5f9ba6de772480b02cea0ac643693c4c33b09c` |
| `comparison.py` | `5e79fb6ba0d4b331ffeeeeebd47dd1e08cf5dd6826f76933fb24a74d10ab1c7a` |
| `face_lock.py` | `913f462986eb6654d213666a815e2403e2f530d41a81667d007e23282fb0438c` |
| `isp_guard_bridge.py` | `8b26e0c8199b58b9675a19f8ea9a6ff4fbbf922dc32b0a3b9cba1b2945d4bd37` |
| `native.py` | `3b1ac66a759317fdebd807ebd0fe3e5719ce7b51b7bfbb014e84fb8ee88f3f6a` |
| `portability.py` | `dd36b23000dcd22dfe3f6ab0b630d6efa9a4b41665db35d0906c61d51f84ee7f` |
| `session.py` | `f6325f7b477a97b6264597479c21c349b5f8e1b7152b53cf798f7f926390f3bb` |
| `session_quality.py` | `fb91ced88a413200830c00aa215f5675fe4d40db8e8224e6a7a0638ecdcf15c4` |
| `short_window_pos.py` | `10baa0d8e516a136bea4f7a604c471c6a3a5de8062e3dab09b2f4f0d293af853` |
| `test_camera_bridge.py` | `cf9ea464f7be4c0b3cabe3b63e5f22c85d91d091c96de461a77da0deaae91d9c` |
| `test_camera_bridge.swift` | `07ef70892b567967a765c4c1e0ad605967e4c3e27f2c9dafd68fefadc4810538` |
| `test_camera_isp_guard.py` | `0f2cf4e444f5288d7f53007cf61834b6fb39e97a74ac7f5ed0a2f89a8a11053f` |
| `test_face_lock.py` | `61ad5942610948fe9e5c3314018c22ecfbbc3b6e272f61421bd76c0c62402fba` |
| `test_portability.py` | `9f7ad1ce2c61067ba3dea8c88edd51a9686936c88f12e8d45721b8df7d640967` |
| `test_short_window_pos.py` | `1c61fa594a136bfd84f8bb5205af50f4c25ff04c609ed19e037ce0040f0bb2ac` |

Unchanged, but read or used:

```text
225ff2b5a5b1c2dde8b987b39fd3c18cba6cba8461dfb175a13751eb35c33b45  LOOP.md
40cbb91063dd61193711cc2716d7d22e3c21b036f341e51e2a6c35c9cf97dd1b  Launch.command
8e5f89f25ee6cdaeb2269d222df72054995dcde0d75ebb5358358f9cbf645756  README-First-Run.txt
1fe5590f951a828e8955d796b33cb9c16b8dc87ed95d3099f5b775b26abc8ff2  README.md
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  __init__.py
5b6ed05e44fa53d75ea5f14b9633068b42be2031249e0ccac22f9bd0c90ef235  __main__.py
e6ee76f2d5ae6dfd20531a882e51b99377421e86035e5c306a2654c7aa1f171f  atomic_export.py
eed8e39892b8532fe592753ba25b911055295168014e2b4a48a4df4ed939b23a  check_mlxtime.py
8031a38cdc9084216f8f7d3663c18bf4d2a09b0421b49db0bda90ec8f81aca6c  comparison_ui.py
b37ee6f27b2f86c27789a959a90e00a11e85c59812fcfca3212cfafa4614f11c  icon.py
fc221693a815ad11260ef94458adfe49df0a72576a43d8a109a4cb90f118c2c7  lan.py
3e64d8d66562008b20788683c2122c463ec6af9aa49ed1335e7fbea70971c577  lan_ui.py
8082e9680c420fc46b6b041938f6d6b8389bb6340a58727bccb7926bb9f5b89b  offline.sb
e851bf02c557912ace8f507cd855fb93a511a4f4ea956dbb164ab0da3c8fc088  preflight.py
53c5fd0958d0e58cf03b93c77352783e4b01e24bdbe655d0c7e3b0efe394bd3c  profile_ui.py
df09927e14654f1323a1528e63108e2948b5247f4e4e620529187480f7d2d8e5  public_audit.py
3b35a404801c5a95c861a614914116b8ce5b76efef268bb76c99162c9fc02ec9  public_main.py
4c9ccace46a75a4f94b9aaf6f60fc90cb5f5315bd0559d60fcf19dc6cc020309  requirements.txt
ce82c84124117e06c24f2cb492f8bb668c8d9b8e1b298b6920c6aaa1d6560d50  settings_ui.py
f48526082145746419cdcfb423e5cfc0b15ebae6e19bab9adefffcf2d1348b7f  synthetic.py
6ff54213ec996bd5f3410da0d941601e5fe2244a1bc0053812a0afa58de27bd7  test_app.py
4a715d30ed63c0a3f9128fd866fa85c326264a860caf55fb31e8b09d85ed63d8  test_awb_guard.py
0e79f395a140c6ee7a0e7c5885a5485d2b5fdec17794f2a8aeb7e04515b2f156  test_camera_resume.py
0d9f40afebfc8d8caea115e367d3c8838e18f704a04c06f3b4938a391420ce3a  test_camera_status.py
2c49135bb83d9b5573558ec5bdfd49244c754be6f768f71f8e7cfe43b7a98463  test_close.py
a4e9019f064829637ca55652be743b4296bccedda763f203e4af7d253ef3e543  test_comparison.py
c436e161ef8960d9c092c9112600d32919762ea8dfb45a571f72e1f0ac600af3  test_lan.py
b0b3c68776a49fb93133cc32912a887e25b08a6f1ab76e86649837900b6a9d03  test_loop.py
6d766e7215aaeef93b89b1fe37e2ae25cfdf7969c37a3572ea8081c82f69575f  test_mlx_guardrails.py
509284520d71bb36a11ceb474fcc494dd4ffe1d09cad44da7c4f2d2f41a75d85  test_offline.py
428f1b23b39c23856d66e3a613ca7c30130d8ba80b63853477cd1a8ae1d1fc8f  test_pairing.py
e6b06f30362b8da073dde021000387b909c54d3c72c9bef57c111dcdbb971f75  test_preflight.py
248339a66acfe1f431169087bfc51a7e28af20c67c08be8a49e2349e4559829e  test_public.py
dc8f8ac5175ee62403335a1b47d361fa61b85bb5ac921a8bc90f21263d38d5eb  test_real_model_parity.py
cdb497ee590f42625b951d4af814f4c794e21793488eb3021b478a75b4802873  test_receiver.py
3363b5ae9ec8439e96ca832edb951563b95eab951b8b4058d6e615c7ccfde7b9  test_session_quality.py
857e56f117743aa11768d7e80b2cacab3b5ac65cb6a800dd91330864d0fba81e  test_soak.py
7e14a3f5ad18005189ed54b31233a981b3cfb82e60eaef5d63b20103f02d6358  test_updater.py
c932e33d210427f308f13894dc53680995cad8d9411286bc7cde0d246d518f5e  test_v4_interactions.py
21942da15145b5385ad9f604781b49ef30cb73d7d6fad2f1c8e0854349303e8e  updater.py
0f2d2a23ffdbaa1d8f57264c8c68d3862a2b0dddd0e2dd57f29a9353c57ddeef  watch_relay.py
```

Outside `mac_app/`, only read or used:

```text
37ba4523c292e70274fd900c6c9166a8a09cdf8cc85b92c385a8ad5253e1cf2f  macpulse/stream.py
e595e795bca223985a25123e1bfca80059ac53b37cd36a62a8f9be89680a2d7b  macpulse/features.py
e178b4a66fbb532153da7fd81ba5657eea7020f67cfff550077e6f8a1fcc1a40  macpulse/pos_decoder.py
84710436fd58e11a7a8176b0dbd5eab32c0dad3d0f692c43ca0eebe775407f0d  macpulse/decoder.py
d767dfc91b47b88c1a8f7f1eb8a357d799017799da138ef14f24b3e90c4e534b  docs/mac-camera-preflight.md
```
