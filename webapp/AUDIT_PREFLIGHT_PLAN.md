# Audit plan · unified webapp preflight candidate at `2bf7fa0`

Committed before any check was run. This file stays unchanged afterwards. Results go into
`AUDIT_PREFLIGHT_REPORT.md`, reproducible checks into `test/preflight_unified_audit.test.mjs`.

The candidate was written by other agents of this project. This audit is by a Claude agent (Opus 5.6). It is not human
verification. Before this commit the full diff `ff7b5dc..2bf7fa0`, the files around it and the project's own reports on
these guards had been read. **No candidate code had been executed.** What reading alone already showed is listed under
"Already seen", so that it is not mistaken for a prediction.

No reviewed file is changed. Repairs are only tried on scratch copies outside git.

| Reviewed | Version |
|---|---|
| Candidate | `2bf7fa0`, tree of `webapp/` `8f2c7e5f8ec94ae810ec70f7623743d8d5b964b3` |
| Its own lock | `6af098f`, section "Unified Preflight Integration Lock" in `webapp/README.md` |
| Baseline, live today | `ff7b5dc` |
| Merge target | `origin/main` at `e36c690`. It changed only `bench/` since `ff7b5dc`. `git merge-tree` finds no conflict, but a fast-forward is not possible |

## Question to decide

May `2bf7fa0` be merged onto `main` and deployed to `https://mirrxor.com`?

- **What is new for a visitor.** One guard can now remove a heart rate that the live site shows (`flicker_veto.mjs`). The other
  three only change text, numbers and, on request, the tracker. So the veto carries most of the risk.
- **Closest rival.** Leave `ff7b5dc` live. Its estimator already compares the pulse with the light in the frame margins.
- **Decisive evidence.** The same frames through `ff7b5dc` and `2bf7fa0`, side by side: which right readings disappear, for whom, and why.

## Locked versions

SHA-256 of the 21 files the candidate changes or adds:

| SHA-256 | File under `webapp/` |
|---|---|
| `bb8fdd4d9e75618b6d86056a673a85a5c0d4572b332f1269207b066c59f9bc64` | `README.md` |
| `1a0d6074a0471a8930b2c49032a27dc95c898fbb10df8f458e60eb04b5d3e307` | `dashboard.e2e.mjs` |
| `e20ed0db148680f2e8129251e32d6338951e1141591e384ecdb56869b109d43f` | `lib/feedback.mjs` |
| `c79e7e7088d546ae6cc08832415432fcc0582f8b8ff8156cf59f4c92cb0dc618` | `phone.e2e.mjs` |
| `42b840c25fb1e71db3452abd3f8134e4aa51236e4793c851eb087f4f40f2d496` | `public/camera.js` |
| `b78c0ce74d4b6dfb59af38d2f4d722ed7eaa23cc0a75b3e6779f89f72f46dd72` | `public/cg_gate.mjs` |
| `7d4c9ac359e5b3a6f48b54ab81012474063c2cb3d24941d1890907ddc07bc1b6` | `public/compression_guard.mjs` |
| `5ded08cb77981e7882c0742d8100541e63014638a81236c64c738dfc7b5527e2` | `public/dashboard.js` |
| `38679bae35275fb1cbb8e0431e5a32593a04bd2d24187ec04a0baf1b3789ffbe` | `public/flicker_veto.mjs` |
| `05115bb0528a34dc8fd91b646367531718ff2b178a65251f12b6f89d62176015` | `public/index.html` |
| `365035b972ac9eb0869f46787d938f2957ea8ec5da1175965c93e75ddc752287` | `public/klt_tracker.mjs` |
| `47b31adf41dfe56b764504ae7b9b058d95a7a0ef456e2ca8d8e009d7e7d757d7` | `public/session_stats.mjs` |
| `4b12544784bfd48c2c064ecc04cc5c5b29a5cffd3254e9697ed98edb2fb2a389` | `public/styles.css` |
| `95565eab81bd7ba9ddfc7ddd20e976fecf8e58d046ca44e798026791fac0a299` | `test/cg_gate.test.mjs` |
| `3aabd7a9bcd6cd26b773fe85d375f35db8c09c7fdc54d8457386e02a084a2ff5` | `test/check_flicker_parity.py` |
| `470897bdc12a0a9d3ece823318a443bfb1eedca4639b2aa06e31ff86038dbcc6` | `test/compression_guard.test.mjs` |
| `b06da5c9ad22a49a5df56c4f8be72dab7c40dec634567d32487251675f29e18e` | `test/fixtures/compression_guard_vectors.json` |
| `dc341b3e70ea72ff1dc26753169c7b7d52482ea12fbacfc225fe26f297deab67` | `test/flicker_veto.test.mjs` |
| `71cb0aab3f8b3dc95fd34063d4355edc99f6da2a18cfecc14f34f89ce8c0d054` | `test/klt_integration.test.mjs` |
| `b35910fae20f37ead6bd60dd5ed34f0dc6d57194ab250a12a95136c3ddf8aad4` | `test/preflight_unified.test.mjs` |
| `07492761aa5e345cebc7f887e12ea2efa1054095d8840e320e54c831810bef83` | `test/session_stats.test.mjs` |

Files the guards depend on. All are **byte-identical to `ff7b5dc`** and to `origin/main`:

| SHA-256 | File |
|---|---|
| `33e7f3296cd5480c6c26590281811c4458e3467ea8ba45127e6960a0eefc4948` | `webapp/public/model_runtime.mjs` |
| `0ad65ffa1ef8a8fdb7932ad1d3c540d7c71dcec954b1fb1d6bf7b20e27500e31` | `webapp/public/face_tracker.mjs` |
| `4556969db3297fa8ef8ef781b2734a94d9ecd9543a175b5e7a7dcaaaee4474e1` | `webapp/public/account.mjs` |
| `c940c55cfc39f77890ded274aae81c2f34d327388a006a3cbe72bdbd5027597d` | `webapp/lib/relay.mjs` |
| `c7835f656457da4840f075faa7de2106cc7cb208782de7d7d22db2f8d50e62dd` | `webapp/lib/account.mjs` |
| `84ae6dae7367ebf4a22a7ba8c50c8ff23433f97fdc346b622f77371b6932d62c` | `webapp/lib/router.mjs` |
| `09549d16cc808c257237314ae89f47100916960bae40de8e7e9f45284f9f8678` | `webapp/api/router.mjs`, the only file in `webapp/api/` |
| `d3b4907e20fa3816f702cd884e52c1a7c04877b5ca4ebb7d95421f39743647f7` | `webapp/vercel.json` |
| `82bcca33b3722c78cc489d3f2ee97b0e50f4ff6cc07419bb73d013c9e51c32aa` | `webapp/package.json` |
| `e61d05bb294419ccb931f7b3d6c9c1e1b75ad23ec88e5d7a35a9ca1a623e6d04` | `webapp/package-lock.json`, so no npm package was added |
| `d782757a8efabf21a7e4ea1a4373879f36e8be3c29602c0e6bea8b6d67fe490a` | `webapp/public/privacy.html` |
| `80f172922481872d6220f67deeaa29eec1e6d06d01b42daba8e8c116efb14904` | `docs/privacy-policy.md` |

The four guard modules are also byte-identical to their source commits `057334f`, `04c2803`, `1d59018` and `4520b40`.
What is new, and what no earlier check covers, is the wiring in `camera.js`, `dashboard.js`, `session_stats.mjs` and `feedback.mjs`.

## Already seen by reading

These are findings to confirm and size, not predictions.

| | Observation |
|---|---|
| a | `lib/relay.mjs:47-56` refuses every POST above 1,024 bytes. The feedback `stats` object grows from 11 to 29 fields. The browser test answers `/api/feedback` itself, so the real limit is never met there |
| b | `/privacy` section 3.6 lists what a feedback summary contains. `stats` is not in that list, neither the 11 old fields nor the 18 new ones |
| c | `publish()` (`camera.js:969-976`) drops a message when status and reason repeat. Veto and lighting results travel inside those messages |
| d | Rule V3 reads all 32 row bands of both side strips without any check of the content. A row without 8 usable pixels is stored as brightness 0 (`camera.js:550`) and up to 15% of the frames may contain such rows |
| e | Every existing camera test draws an oval on a flat, noise-free wall. No shoulders, no breathing in the strips, and perfectly even frame times |
| f | Sibling branch `49eaf43` measured that rule CG5 falsely flags dark skin under tungsten light with raised blue noise in 24 of 24 trials and light skin in 0 of 24. The candidate ships that CG5 |
| g | `captureMeta()` always reports `raw_canvas` without a bitrate, so the 0.015 bppf guard can never judge compression on the site |
| h | The lighting check runs only after 20 s of accepted frames. The pixel filter before it already drops pixels with G below 25 or B below 15 |
| i | Switching KLT off resets the KLT tracker but not the standard tracker, whose last position dates from the moment KLT took over |
| j | The lighting check is wrapped in `try`. The flicker check beside it is not, and any error there ends the camera session |
| k | A model name chosen in a weight file goes into the CSV unescaped. That line is older than the candidate |

## Words

- **Window**: 20 s, judged once per second. **Right reading**: within 5 BPM of the simulated pulse.
- **Extra withheld**: windows with a right reading at `ff7b5dc` and none at `2bf7fa0`, divided by all windows with a right reading at `ff7b5dc`.
- **Skin groups**: Fitzpatrick I-II, III-IV and V-VI with the project's own brightness and pulse strength (`2746812:scenarios.py`): green level
  0.95-1.10, 0.68-0.84 and 0.35-0.48 of the exposure, green pulse 0.38-0.45%, 0.29-0.36% and 0.21-0.26%.

## Scenes

**Strip level.** Series go straight into `evaluateFlickerPreflight()`. Noise is the project's own (`923f375:simulator.py`): 0.16 levels per patch
and 0.18 per row. Uneven frame times are its scenario C04: 2.4% of a frame. Only the brightness of the wall is varied: 120 (its own
value), 65, 45, 30 and 24. The clean scenes of its lighting benchmark use walls from 13 to 115. The candidate BPM is the true one. 400 independent windows per cell.

**Pixel level.** Whole frames of 320 × 240 go through `startCamera()` of both versions at the same time, 30 fps, same clock. A shaded face with hair and neck,
**shoulders in a shirt**, a wall with a mild gradient. White noise of 2 levels per pixel plus blockwise noise of 0.41 levels per 16 × 16 block, which
gives the project's 0.16 per patch and about its 0.18 per row. Shoulders rise by 1 pixel at 13-17 breaths a minute. Three shirts: navy, grey, white.
Head sway below 1 pixel. **No lamp flickers in any scene unless the probe says so.** 60 s per session. The session is the statistical unit.

Seeds: strips 51000+ and, once after the freeze, 52000+. Pixels 41000+ and, once after the freeze, 42000+.
A scene counts only if `ff7b5dc` gives a right reading in at least half of its windows for that skin group.

## Severity

| Level | Meaning |
|---|---|
| **High** | Introduced by the candidate and: a right reading is lost in more than 5% of windows in a scene without periodic light, or lost for more than 10 s after one harmless movement beside the face. Lost readings that differ by more than 5 points between skin groups. A reading that differs from `ff7b5dc` with KLT off, other than by a veto. A reachable crash. Any new way to run script, inject a formula or pollute a prototype. Data leaving the device without a consent step |
| **Medium** | Introduced or made worse by the candidate and: readings lost in 2-5% of windows or for 2-10 s after a movement. A red lighting hint although the reading is right, in more than 5% of windows or with a skin gap above 5 points. Feedback refused that `ff7b5dc` accepts. Wrong counts in Settings, CSV or feedback. Data sent with consent but not named in the privacy page. A guard that cannot do what its label says |
| **Low** | Wording, bookkeeping, opt-in features only, robustness without a reachable trigger, or older than the candidate |

The project's own limits stand behind these numbers: false vetoes at most 2% (`923f375`), dark skin at most 5% with a gap of at most 5 points (`2746812`, G4).
Rates come with 95% intervals. High needs the lower end of the interval above the limit. A lost reading weighs more than a wrong hint, so a wrong hint alone is never High.

## Verdict

| Verdict | Rule |
|---|---|
| **HOLD** | At least one High, or a probe marked "must hold" fails |
| **CONDITIONAL-GO** | No High. At least one Medium. The report names what has to be repaired before the deployment and what may follow |
| **GO** | Low findings only |

The report gives one verdict for merge and deployment as it is, and one for each guard alone, so that a clean part need not wait for the others.
Every named repair is first tried on a scratch copy against the gate mode below.

## Probes

| # | Attack | Limit | Must hold | Expected |
|---|---|---|---|---|
| **P1** | **Strip geometry.** 5,000 random boxes (outside the frame, zero size, NaN) and named screens: portrait phone 135 × 240, ultra-wide 320 × 134, 64 × 64, face at each edge, no background. Every pixel read is recorded | No error, no NaN, no read outside the frame, no strip pixel inside the locked face box | yes | Holds |
| **P2** | **Own face in the strips.** Faces 45-80% as wide as the frame, front light and side light, all skin groups. Shaded dark skin falls below the skin rule (`face_tracker.mjs:63`) and then counts as background | Extra withheld at most 2%, skin gap at most 5 points | | Some leakage on dark skin, but too weak to veto |
| **P3** | **False vetoes at rest.** No flicker, no movement except breathing. (a) strips by wall brightness, one or both sides visible, even and uneven frame times. (b) pixels by wall, shirt and skin group, against `ff7b5dc` | 2% / 5% | | (a) about 0-1% at 120, 1-4% at 45, 8-15% at 24 with uneven times. (b) unknown, shoulders were never tested |
| **P4** | **False vetoes after a movement beside the face.** One hand in one strip for 1.5 s. One person walking behind for 2.5 s. The face is untouched | 2 s / 10 s extra per event | | Fails by V3, 15-20 s per event |
| **P5** | **Lighting hint and skin tone.** Even light, right reading. Neutral daylight, monitor and tungsten, 45-150 lux, face 20-32% of the frame width, all skin groups | Red hint at most 5%, gap at most 5 points | | Fails under tungsten for V-VI, holds in neutral light |
| **P6** | **KLT off by default.** `?klt` missing, empty, `0`, `true`, repeated. A tracker that throws on any use, count of large buffers. All readings of three sessions against `ff7b5dc` | No KLT state, no difference except vetoes | yes | Holds |
| **P7** | **KLT switched during a session** and 20 camera starts and stops. Region centres after switching off against a tracker that never left standard mode | Finite, inside the frame, within 3% of the width after 3 frames, no timer left, memory flat | | Coordinates fine, 5-10 misplaced frames |
| **P8** | **Hostile input.** Feedback JSON (`__proto__`, nested, huge, wrong types), `?klt=<script>`, camera settings as strings, NaN, 1e309, model names as formulas | Nothing new accepted, no HTML, no formula from a new field | yes | Holds. The old model name is still open |
| **P9** | **Payload size.** Statistics from the real code, notes the page allows (180 characters) in Latin, Cyrillic, Arabic, Hindi, Tamil, Chinese and emoji, sent through the real router | Every note accepted that `ff7b5dc` accepts | | Fails from about 95 characters in three-byte scripts |
| **P10** | **CSP and Vercel Hobby.** Headers, inline code, `/privacy`, `/pair`, emblem, theme switch, `api/` | Unchanged against `ff7b5dc`, only `router.mjs` | yes | Holds |
| **P11** | **Long session.** 5,400 frames (3 min at 30 fps) through all guards. Memory after collection, NaN, time per frame and per one-second evaluation against `ff7b5dc` | Growth below 2 MB from minute 2 to 3, no NaN, 95% of frames below 8 ms and evaluation below 33 ms on this Mac | yes | Holds |
| **P12** | **All guards at once.** Flicker, tinted dim light, 20 fps and KLT loss in the same seconds. Statistics, CSV, feedback, and the real page in Chromium | One CSV value per line, valid payload, time adds up, veto count equals vetoed windows | | Holds except the count, which stays at 1 |
| **P13** | **Stale hint.** The light is repaired while readings stay withheld for the same reason | Hint follows within 3 s | | Fails |
| **P14** | **Disclosure.** Each field of `stats` against `/privacy`, `docs/privacy-policy.md` and the summary shown before sending | All named | | Fails |
| **P15** | **Too dark to measure.** Light is lowered step by step for each skin group | Some lighting hint appears where readings stop because of darkness | | Fails, the page keeps saying "Collecting 20 s" |
| **P16** | **Capture guard.** All camera settings the page can report | The label claims nothing it cannot know | | Fails, always "Uncompressed canvas" |
| **P17** | **Safari's engine.** The modules in JavaScriptCore with the same inputs | Same decisions | yes | Holds |
| **P18** | **Real flicker is still stopped.** Rolling stripes and red-phosphor lamp at 72 BPM, pixel level | At least 95% of windows without a reading | yes | Holds. Keeps a repair from passing by switching the veto off |
| **P19** | **Merge.** All tests on `e36c690` merged with `2bf7fa0` | All pass | yes | Holds |

Before the probes, the candidate's own results are reproduced: 179 Node tests in one process, then both Chromium tests one after the other.

## Test file

- By default a test passes when the behaviour is as the report describes it, so the suite documents the defects.
- `WEB_PREFLIGHT_AUDIT_GATE=1` makes the same tests demand the limits above. A repair branch can use that as its gate.
- `WEB_PREFLIGHT_AUDIT_ROOT=<folder>` points the tests at another copy of `webapp/`. `WEB_PREFLIGHT_AUDIT_FULL=1` runs the full sample sizes.
  The Chromium part runs when `CHROMIUM_PATH` is set.
- The gate must fail for a veto that always fires and for one that never fires.
- Must-hold tests are checked by breaking the code on purpose in a scratch copy.

## Limits of this audit

Everything is synthetic. No camera is opened, and no real recording with a visible background was available, only averaged face regions. No phone and no
Safari window is used. The live site is not contacted. If a scene here is wrong, it is wrong for both versions alike, because they always see the same frames.
