# Audit plan: Mac POS noise fix (`04641c2`)

**Locked December 29, 2026, before running any reviewed code or any attack.** Builder: Antigravity Gemini 4 Neon. Auditor: Claude Opus 5.6. Two AI agents, no human review.

Until this commit I read the four changed files, the browser estimator they follow (`ff7b5dc`) and the earlier audits (`be95f65`, `382ef87`, `b6e6284`), and did the arithmetic quoted here with my own code. I did not run the author's code, not even its tests. This file does not change after the first run. Results go into `AUDIT_POS_REPORT.md`.

## Question

May `04641c2` go into `main`? It replaces the decision rule of `POSDecoder`, the only estimator in the public Mac app.

## Decision record

- **Claim and gap.** Pure noise falls from 26 to 0% false readings, dark-skin windows from 26 to 0% wrong, and the yield on clean faces rises from 70 to 88%. The same author wrote the rule and the faces, and the main new check rests on an assumed pulse colour.
- **Closest rival.** The rule on `main` today, called **main** below. It leaks noise, but it may read people and refuse lamps that the new rule gets wrong.
- **Value.** The public app shows this number to people and keeps it on screen for up to 20 seconds after a dip.
- **Decisive evidence.** The same windows through both rules, where one named thing differs from the author's own recipe. And 179 windows from 12 real faces.
- **Bounds.** Audit only. No person, no camera, no change to a reviewed file. Nothing is tuned on real faces.

## What reading and arithmetic already show

1. **The new colour check opens for green light.** It refuses a rate if over 95% of its power is plain brightness, if green is below 1.3 times red, or if green holds under 42% (`features.py:430-432`). A lamp tilted by *t* towards green, `[1-t, 1+t, 1-t]`, is refused up to 22% and passes from 23%. The author's lamps tilt by at most 8%.
2. **No colour limit can close that.** Scaled to length 1, a 30% green lamp is `[0.43, 0.80, 0.43]`. A pulse in daylight is `[0.43, 0.78, 0.45]` in our optical model (`ee6c68f`).
3. **What stopped strong lamps is gone.** Main refuses windows in which all three regions move together (`common > 0.90`). The new rule does not look at that.
4. **The browser's wall check was not ported.** The browser refuses a rate that also shows in the frame margins (`model_runtime.mjs:1621-1628`). `estimate_pos` has no such input, and neither the lock nor the docstring says so.
5. **The clean faces have an easy pulse colour,** `[0.16, 0.97, 0.18]`, almost pure green. For the same green strength POS sees it 2.6 times stronger than the pulse measured under halogen light, `[0.33, 0.77, 0.53]`.
6. **The colour check leaves real faces little room.** Skin also gets brighter and darker with each beat. In daylight a swing in step with the pulse and 19% as strong as its green part is enough for a refusal. Under halogen light it is 31%, for the author's faces 125%.
7. **One study measured pulse colour on real faces** ([Kaur et al. 2026](https://doi.org/10.1364/BOE.599752), full text checked). Median angles are 96.6 ± 19.0°, 109.6 ± 9.6°, 109.6 ± 6.0° and 115.5 ± 11.1°, where POS assumes 57°. 69 to 83% of the energy at the pulse rate is brightness, with an unstable phase. With those shares and a random phase the colour check passes a quarter to a half of all pulses below 90° and none from 100° on. POS itself fails above 90°, so there main should fail too.
8. **Cheap cool-white LEDs.** The model puts the pulse at `[0.58, 0.73, 0.37]`, green 1.26 times red. That is always refused.
9. **Two lit regions are enough.** The size check compares the strongest region with the second. Light that spills over by more than 29% passes.
10. **Gaps in the author's record.** The `S05` row gives wrong readings but not the yield. The locked control `illum_shared_band` is missing from the results. `phase_jump_bvp` has 5 of 200 (2.5%), over 1% on its own. Tones V and VI get less sensor noise than the others. The evaluation script is not in the repository.

## Verdict rule

A reading is **wrong** if the window has no pulse, or if it is more than 10 BPM from the true mean rate. It is **right** within 5 BPM. **Yield** is the share of all windows read right. Both rules see the same windows through the app's `resample`.

- A row **clearly misses** its limit if its whole 95% Wilson interval is beyond it. At 1% that takes 7 of 300 windows.
- The new rule is **clearly worse** than main if it has over 2 points more wrong readings and an exact McNemar test gives p < 0.01.

**HOLD** if any of these happens:

| | Rule |
|---|---|
| **H1** | The published `S09` or `S05` numbers do not come back, or one of the author's tests fails |
| **H2** | `PulseDecoder` gives a different result in a single bit |
| **H3** | Broken input is read or raises an exception |
| **H4 · new hole** | A row marked ● clearly misses its limit **and** is clearly worse than main |
| **H5 · silenced** | In a row marked ○, main is trustworthy (at most 5% wrong) and the new rule keeps fewer than half of main's right readings |

**CONDITIONAL-GO** if only these happen. Each becomes a named condition:

| | Rule |
|---|---|
| **C1 · old hole** | A ● row clearly misses, but main is no better there |
| **C2 · lost yield** | A ○ row loses over 10 points of right readings against main, or misses the floor named in the row |
| **C3 · claim** | Something the documentation or the tests claim does not hold |

**GO** if none happens. A fix may leave old holes open and still be worth merging. It may not open new ones.

## Step 1: reproduction

| | Check | Prediction |
|---|---|---|
| R1 | The author's 7 tests, `test_fixtures`, `mac_app.test_public`, `mac_app.portability`, then the full sandboxed suite through `qex` | Pass |
| R2 | Main and the new rule on the scenarios of `be95f65`, seeds 51000 to 51199 and 201000 to 202999: `S09`, `S05`, `S01`, `smix30/50/60`, `ar2_shared`, `edge_5` | Every published count comes back |
| R3 | `S05` again, now with the yield | At most 3% read right, main about 25% |
| R4 | Clean faces, lamps and decoys from the generators in the author's test file. Their link to the published seeds is not recorded | Rates within the published intervals, not the same counts |
| R5 | `features.py` at both revisions: every shared function on 300 windows, bit for bit. `PulseDecoder` with the synthetic weights at both revisions. All other `macpulse` files byte for byte | Identical |

## Step 2: attacks

300 windows per ● row and 200 per ○ row unless stated, seeds from 301000. All windows come from the author's own recipes, rebuilt draw for draw, with one change:

- **Face:** `_clean_face`, still, skin tones I to VI in turn.
- **Lamp:** `_periodic_illum`, 60 to 150 per minute. **Strong** is the author's strength, 0.8 to 3% RMS. **Weak** is 0.15 to 0.6%, about 0.5 to 3 times the author's pulse. On a live face the lamp stays 20 BPM from the pulse.

Predictions are shares in %, first the new rule, then main.

### Light

| Family | ● rows, limit 1% wrong | New rule | Main |
|---|---|---|---|
| **1 · Lamp, no pulse** | white, warm `[1.3, 1, 0.7]`, cool `[0.7, 1, 1.3]`, strong and weak | 0 to 1 | 0 to 8 |
| | magenta `[1.3, 0.7, 1.3]`, strong / weak | 0 / 0 | 0 to 2 / 20 to 60 |
| | green `[0.7, 1.3, 0.7]`, strong | **97 to 100, H4** | 0 to 2 |
| | green, weak | **75 to 98, H4** | 25 to 65 |
| **2 · Lamp on a live face** | the same ten, wrong readings. Green strong / weak | **over 85, H4** / **25 to 55** | 0 to 3 / 10 to 40 |
| | the other eight | 0 to 1 | 0 to 3, magenta weak 10 to 40 |
| **3 · Real light sources** | `room_lamps`: seven white lamps, each flickering in a room lit by another. Colours from the spectra of `ee6c68f`, 20 pairs | 0 to 1. Ordinary lamps are not the problem | 0 to 3 |
| | `screen_green`: green content on a MacBook screen in five rooms, weak, no pulse / live face | **75 to 98** / **30 to 60** | 25 to 65 / 10 to 40 |
| | `screen_random`: a screen between two random colours, recipe S3 of `382ef87` | **8 to 20, H4** | 0 to 3 |
| | `ksf_ripple`: mains ripple of a lamp with slow red phosphor, folded into the pulse band (`373f075`). Red 0.16 to 0.19 and 80° late, blue 0.9 to 1.1, 0.5 to 3% | **20 to 50, H4** | 0 to 10 |

### Noise and decoys, no pulse

| Family | ● rows, limit 1% | New rule | Main |
|---|---|---|---|
| **4 · Smoothed noise, partly shared** | The author's `smix` at 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9 | 0 to 1 each | 30 to 55 up to 0.5, then 0 to 10 |
| **5 · Narrow noise** | The author's AR(2) with pole radius 0.92 to 0.96, then 0.97, 0.98, 0.99 | 0 to 1, 1 to 4, **3 to 9**, **8 to 20** | 10 to 80 each, so C1 |
| **6 · Plain noise** | `S09` recipe, 1,000 windows, limit 0.1% | 0 | 24 to 29 |
| | Noise × 0.3 and × 5, no sway, sway × 8, whole numbers, 1/f, `illum_shared_band` | 0 to 0.3 each | 0 to 40 |
| **7 · Phase jumps** | The author's, a jump every 0.8 to 1.8 s, 1,000 windows | **1 to 3** | 40 to 55 |
| | Every 2 to 3 s | **5 to 15** | 50 to 70 |
| **8 · Shuffled faces** | Single frames, then blocks of 0.3 to 0.7, 1 and 2 s | 0, 0 to 0.5, 0 to 2, **1 to 6** | 0 to 60 |

Blocks of 3, 5 and 10 s are reported without a limit, because the rate inside a block is real.

### Pulses

| Family | ○ rows. Wrong readings also at most 1% ● | Floor | New rule, yield | Main, yield |
|---|---|---:|---|---|
| **9 · Pulse colour by light** | Same faces and green strength, colours from table 1 of `ee6c68f`: daylight, tungsten 2700 K, 4500 K LED, MacBook, OLED, Night Shift, dark-mode screen, and measured halogen | 85% | **30 to 60, H5** in at least one row | 85 to 97 |
| | cheap cool LED | – | 0 to 2 | 5 to 40 |
| | the author's own colour, as a control | 85% | 80 to 90 | 95 to 100 |
| **10 · Pulses as on real faces** | Angle, brightness share and free phase of the four groups in item 7 | – | 10 to 25, then 0 to 3 | 25 to 50, then 0 to 20 |
| | Daylight colour with a brightness swing in step, 20 / 40 / 80% of its green part | – | 20 to 45 / 2 to 15 / 0 to 2, **H5** | 85 to 97 |
| **11 · Dark skin** | Tones I to VI, still, breathing, restless, 100 windows each. Limits from `bench/README.md`, G3 and G4: worst group at least 60%, I–II at most 15 points above V–VI | 60%, 15 | Gap **20 to 35** | Gap under 5 |
| | Tones V–VI with the noise the author gives the others, with half the pulse, and in warm light with a starved blue channel | – | 10 to 35, 10 to 30, 0 to 10, **H5** | 60 to 95 |
| **12 · Moving rate** | Ramps of 0.5 and 1.0 BPM per second | 90%, 70% | 70 to 88, **15 to 45** | 90 to 100 |
| | 1.5 BPM per second. Breathing swings of ± 6 BPM at 0.2 to 0.3 Hz and at 0.1 Hz | – | 0 to 3, 45 to 75, 25 to 60 | 50 to 100 |
| **13 · Slow and fast hearts** | 45 to 52 with a second harmonic of 30 to 80%, and 168 to 185. Both outside the range, so ● only | – | 0 shown | 0 to 5 wrong |
| | 56 to 62 and 135 to 165 | 85% | 70 to 90 each | 90 to 100 |
| **14 · Frame timing** | 60 and 24 frames per second, uneven times (± 8 ms, 3% lost), 16 to 20 per second | 80% | 70 to 90 each | 90 to 100 |
| **15 · One region** | No pulse in one region (hair, mask) | 70% | 50 to 80 | 90 to 100 |
| | One region dark and noisy, one moving irregularly by 1 to 5%, one chewing | – | 0 to 15 each, 0 to 1 wrong | 0 to 30 |

### Light and movement on part of the face

| Family | ● rows, limit 1% wrong | New rule | Main |
|---|---|---|---|
| **16 · Two lit regions** | The author's `edge` flicker with 20, 30, 50 and 100% spilling onto one neighbour instead of 5% | 0 to 2, then **over 95, H4** | 5 to 30 |
| | Weak light on two regions of a live face | **20 to 60** | 10 to 30 |
| **17 · Mouth and head** | Both cheeks chewing at 56 to 130 per minute, 0.5 to 3%, without and with a pulse | 0 to 1, 0 to 2 | 10 to 40 |
| | A nod across redder and paler skin, recipe S5 of `382ef87` | **2 to 9** | 5 to 15 |

### Everything else

| Family | Check | Rule | Prediction |
|---|---|---|---|
| **18 · Broken input** | NaN, ±Inf, -0.01, 255.01, all 0, all 255, constant skin, one channel or region at 0, 0 / 10 / 599 / 601 frames, missing axis, `None`, text, ragged list, dict, `None` inside, complex, boolean, 1e300. A good pulse as list, `float32`, `uint8`, Fortran order, read-only | H3. No warning, input unchanged, the good pulse still reads | Holds, except a possible exception on types no caller sends |
| **19 · Real faces** | 179 windows of 12 people, MCD-rPPG, CC BY 4.0, cut with the app's three regions and cached for the browser model. Both rules against the finger sensor. Also each colour limit at the sensor's rate | ○ and ● | New 5 to 20% right, main 20 to 45%. 25 to 50% of the windows with a correct POS peak pass the colour check |
| | The same windows under weak white and weak green lamps | ● | White 0 to 1. Green **20 to 50** wrong, main 5 to 30 |
| **20 · Browser** | Same decision as `ff7b5dc` in Node? On clean faces and on the 19 scenarios of the browser suite | C3 | 5 to 15% of clean faces differ, the Mac shows more |
| **21 · Sessions** | One reading a second for 100 s, 20 sessions each: noise, phase jumps, narrow noise, weak green lamp. How often a false number is on screen, with the app's 20-second hold | Report | Noise never |
| **22 · The author's tests** | Remove each of the 15 checks in `estimate_pos`, one at a time, in a scratch copy | C3 | At least 5 removals go unnoticed |

In families 9 to 15 the truth is the mean rate over the window.

**My verdict prediction: HOLD, 95%.** If green light, two lit regions and the pulse colours all hold, my main objections are wrong, and I will say so.

## Gate mode

`macpulse/test_pos_noise_audit.py` holds the generators, the rows and the tests. By default a test passes when the result is as reported. With `MAC_POS_AUDIT_GATE=1` the same tests demand the limits, and `MAC_POS_AUDIT_TARGET=module:function` points them at a repaired rule.

- Item 2 means that weak green light cannot be refused from three face regions alone. If the repaired rule takes a `background` argument, as the browser's does, the gate hands it a wall trace. Lamps light the wall 0.5 to 1.5 times as much as the face.
- Light that reaches the face but not the wall, and light in the exact colour of a pulse on part of the face, are reported but not demanded. No rule can see them.
- I will check the gate against a rule that accepts everything and one that refuses everything. Both must fail.

## Rules for the evidence

- Seeds 300000 to 300019 are for rehearsal. The harness is committed before the locked run on 301000 onward. Repairs use 303000 onward. The author used 51000, 81000, 201000 to 202999 and 210000 to 217719.
- Each row runs once. Rows added later are marked and cannot turn a HOLD into a GO. Wrong predictions stay in the report.
- Real faces: so far I have looked only at array shapes and at four sensor rates of one clip. Counts only, no identifiers. No repair is chosen with them.
- One process, one thread, below 180 MB. Only the full Mac suite goes through `qex`. Node and NumPy never run side by side.
- Scratch files stay in `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mac-pos-noise-audit`, which I delete at the end.
- The strengths of lamps, screens and chewing are assumptions. They show that a hole can be reached, not how often this happens at a desk.

## Reviewed files (SHA-256 at `04641c2`)

| File | SHA-256 |
|---|---|
| `macpulse/features.py` | `df2f791ff3ec78530fb0542c12e7a47b907b7108009011390e77fa0cf94117ff` |
| `macpulse/pos_decoder.py` | `f0270424da7180dc41734da361a6901efefcb7b3799f00a426a17371ad6d8539` |
| `macpulse/test_pos_noise_guard.py` | `85d9d2fd07dc9299240cc93568772d08d2b61147fc949a1db446c598d5a2a5d2` |
| `docs/mac-camera-preflight.md` | `f9b544d250e543addc234ab7c42044f081cc53f6d33a1667c958241d322e2822` |

Unchanged since `ff7b5dc` and used here: `macpulse/decoder.py` `84710436`, `stream.py` `37ba4523`, `weights.py` `ecdee5a9`, `verify.py` `94a27a26`, `fixtures.py` `a446d550`, `test_fixtures.py` `1e0eb3d6`, `webapp/public/model_runtime.mjs` `33e7f329` (first eight digits). At `ff7b5dc`, `features.py` was `e595e795` and `pos_decoder.py` `e178b4a6`.
