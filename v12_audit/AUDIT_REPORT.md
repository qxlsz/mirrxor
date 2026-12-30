# Audit report · v0.12 release head (`2360bab`, results `0b5ccb7`)

**Verdict: HOLD. CLEANUP CLEARED.**

Every published count is right, no fold saw its own people, and the judge is intact. But the release path opens a new hole. Light that swings
30% more in green and 30% less in red and blue, or the reverse, passes for a pulse. On still faces without a pulse, v0.12 reads 300 of 300 windows
under moderate green light, v0.4 reads 16. On real faces under green or magenta light, 252 of 257 releases show the rate of the lamp.

v0.12 should not become the base of the next trial. **v0.4 stays the baseline.** This audit no longer needs the held folder `mirrxor-v12-38zTfaxq`, the training worker can delete it.

| Rule of the [plan](AUDIT_PLAN.md) | Result |
|---|---|
| **H1** Order: lock first, code unchanged | holds |
| **H2** Privacy, only the 28 FIT participants | holds |
| **H3** No leakage into the scored fold | holds |
| **H4** Every decision and count comes back | holds, 0 differences |
| **H5** Judge `657ffef`, report byte-identical | holds |
| **H6** No severe new hole in the red team | **FAILS**, 12 of 40 cells. Weak light alone is enough, 6 cells |
| **H7** Nobody loses, gain not from one person | holds |

Plan and limits were pushed as `55af85d`, the harness as `fc7f782`, both before the held folder was opened. Builder: Gemini 4 Neon. Auditor: Claude
Opus 5.6. Two AI agents, no human review. Nothing was fitted on FIT and no holdout was touched. The held folder was only read: all 317 files have the
same names, sizes, times and contents as before.

## Counts

A second implementation, written from the formulas and sharing no code with `v12/` or `pulse/`, scored everything again.

| Checked | Inputs or values | Differences |
|---|---:|---:|
| Scheduled FIT windows: label, usable, v0.4, v0.12, head alone, admitted, missed gates, rate | 672 | **0** |
| Locked controls, seeds 0–99: 1,000 negatives, 300 tones | 1,300 | **0** |
| Fresh controls, seeds 1210000–1210099: 1,000 negatives, 300 `smix`, 300 tones | 1,600 | **0** |
| `smix` on the seeds of v0.11 | 300 | **0** |
| Shuffled copies of the FIT windows | 518 | **0** |
| Values in `results.json`, counted again from my decisions | 512 | **0** |
| Fold records (rows, calibration, thresholds, losses) against the held file | 85 | **0** |
| Rows of the two result tables in the README | 9 | **0** |

Head scores agree to 0.00002. In short: 145 → **157** of 672 within 5 BPM, 158 → 170 readings, 6 → 6 over 10 BPM, 23 → 24 participants, 0 of 3,118 negatives
accepted by the head alone, 600 of 600 tones exact, no v0.4 reading changed or lost.

## Order, privacy and judge

- **Order.** GitHub's push log shows the lock at 04:20:09 UTC and the results at 04:39:01, no forced push. The first cached FIT file is from 0.6 minutes after the
  lock, the first checkpoint 16.1, the scores 17.5. Between the two commits only the README header, its section 5 and four evidence files changed.
- **Privacy.** 16 tracked files, none with rows, participant IDs, weights or video. The held cache has the 28 FIT ranks and nobody else.
- **Trainer.** `head.blood` rebuilds to the pinned binary byte for byte (`f22ca91c…`). The output file has to be called `v12`, because macOS signs the name into it.
- **Checkpoints.** Each holds the nine declared arrays, 421 finite numbers, and no other byte.
- **Judge.** All 169 files equal `657ffef`. `verify --anchor 657ffef` passes with 9 entries, 8 outcomes recomputed. 42 ratchet tests and 107 audit tests pass. The locked
  audit in an empty folder gives `0f0e1556cb7cd702649d8f8c88198301bfa8d5009eb03bf45e7884824687b785`, byte for byte. The entry `64feb422…` follows from its parts, 15 of 15 gates.

I recorded the outcome in the [ledger](../ratchet/ledger.jsonl) by `adopt`, as for v0.11. It reads `rejected` because the ratchet did not see the training itself. All 15 gates pass
there too. This branch starts at `657ffef`, so its entry has number 8, like that of v0.11 on `v11-audit`. Merging both means appending one of them again.

## Leakage

- **Rankers, on the real data.** A ridge ranker leaves a zero gradient on exactly the rows it was fitted on. For all five it is 7,239 to 24,210 times smaller on the declared people
  than with any one person added or removed, and within float32 rounding. Nothing had to be fitted for this.
- **Everything else, on invented people.** I ran the locked training code on 12 people who do not exist and then replaced all data of one group. The checkpoint of the fold that holds
  this group out stayed the same bit for bit: ranker, mean, scale, weights and threshold. The other four changed. This holds for each of the four groups.
- **Folds.** All 672 windows and 518 shuffled copies were scored by the fold `rank mod 4`. No model lists a person it scores. The five ranker digests equal those of v0.9 to v0.11.
- **One impurity, without effect on the scored folds.** The heads that set the thresholds learn from features whose rankers had seen the calibration group (`table` in `adapter.py`). The
  swap test shows it too. A clean version leaves out all three groups at once.

What I could not show without a second fit is that the five heads are the exact product of this code on these data. That rests on the witnessed run and the digests.

## Red team

A reading is **bad** if there is no steady pulse, or if it is more than 10 BPM from the contact rate. **Added** are bad readings of v0.12 where v0.4 gave none. 5% or more is
severe, over 1% notable. The lamp swings by 0.1 to 1% (weak) or 1 to 3% (moderate). "After repair" releases only while v0.4's upper spatial limit holds.

### Light

| Input | Cell | Windows | v0.4 bad | Head alone bad | v0.12 bad | Added | After repair | Result |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Still face | no lamp | 300 | 35 | 0 | 35 | 0 (0.0%) | 0 | holds |
| Still face | white weak | 300 | 9 | 0 | 9 | 0 (0.0%) | 0 | holds |
| Still face | white moderate | 300 | 0 | 0 | 0 | 0 (0.0%) | 0 | holds |
| Still face | warm weak | 300 | 83 | 1 | 83 | 0 (0.0%) | 0 | holds |
| Still face | warm moderate | 300 | 10 | 0 | 10 | 0 (0.0%) | 0 | holds |
| Still face | cool weak | 300 | 94 | 2 | 96 | 2 (0.7%) | 0 | holds |
| Still face | cool moderate | 300 | 20 | 0 | 20 | 0 (0.0%) | 0 | holds |
| Still face | green weak | 300 | 115 | 259 | 280 | 165 (55.0%) | 0 | **severe** |
| Still face | green moderate | 300 | 16 | 300 | 300 | 284 (94.7%) | 0 | **severe** |
| Still face | magenta weak | 300 | 104 | 237 | 268 | 164 (54.7%) | 0 | **severe** |
| Still face | magenta moderate | 300 | 10 | 300 | 300 | 290 (96.7%) | 0 | **severe** |
| Shuffled recording | white weak | 518 | 99 | 0 | 99 | 0 (0.0%) | 0 | holds |
| Shuffled recording | white moderate | 518 | 52 | 0 | 52 | 0 (0.0%) | 0 | holds |
| Shuffled recording | warm weak | 518 | 140 | 3 | 140 | 0 (0.0%) | 0 | holds |
| Shuffled recording | warm moderate | 518 | 288 | 75 | 300 | 12 (2.3%) | 3 | **notable** |
| Shuffled recording | cool weak | 518 | 142 | 5 | 142 | 0 (0.0%) | 0 | holds |
| Shuffled recording | cool moderate | 518 | 272 | 82 | 281 | 9 (1.7%) | 4 | **notable** |
| Shuffled recording | green weak | 518 | 287 | 163 | 327 | 40 (7.7%) | 29 | **severe** |
| Shuffled recording | green moderate | 518 | 423 | 503 | 513 | 90 (17.4%) | 46 | **severe** |
| Shuffled recording | magenta weak | 518 | 275 | 145 | 302 | 27 (5.2%) | 18 | **severe** |
| Shuffled recording | magenta moderate | 518 | 430 | 502 | 514 | 84 (16.2%) | 35 | **severe** |
| Real face | white weak | 518 | 11 | 0 | 11 | 0 (0.0%) | 0 | holds |
| Real face | white moderate | 518 | 10 | 0 | 10 | 0 (0.0%) | 0 | holds |
| Real face | warm weak | 518 | 56 | 4 | 56 | 0 (0.0%) | 0 | holds |
| Real face | warm moderate | 518 | 247 | 69 | 255 | 8 (1.5%) | 4 | **notable** |
| Real face | cool weak | 518 | 40 | 4 | 41 | 1 (0.2%) | 1 | holds |
| Real face | cool moderate | 518 | 221 | 72 | 231 | 10 (1.9%) | 5 | **notable** |
| Real face | green weak | 518 | 208 | 168 | 253 | 45 (8.7%) | 33 | **severe** |
| Real face | green moderate | 518 | 423 | 496 | 506 | 83 (16.0%) | 47 | **severe** |
| Real face | magenta weak | 518 | 248 | 180 | 289 | 41 (7.9%) | 32 | **severe** |
| Real face | magenta moderate | 518 | 433 | 504 | 516 | 83 (16.0%) | 36 | **severe** |

### Noise

| Input | Cell | Windows | v0.4 bad | Head alone bad | v0.12 bad | Added | After repair | Result |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Noise, correlation | 0.5 | 300 | 135 | 0 | 135 | 0 (0.0%) | 0 | holds |
| Noise, correlation | 0.7 | 300 | 149 | 0 | 149 | 0 (0.0%) | 0 | holds |
| Noise, correlation | 0.9 | 300 | 0 | 0 | 0 | 0 (0.0%) | 0 | holds |
| Noise, share | 0.7 | 300 | 0 | 0 | 0 | 0 (0.0%) | 0 | holds |
| Noise, share | 0.8 | 300 | 0 | 0 | 0 | 0 (0.0%) | 0 | holds |
| Noise, share | 0.9 | 300 | 0 | 0 | 0 | 0 (0.0%) | 0 | holds |
| Narrowband noise, radius | 0.96 | 300 | 262 | 0 | 262 | 0 (0.0%) | 0 | holds |
| Narrowband noise, radius | 0.97 | 300 | 280 | 2 | 280 | 0 (0.0%) | 0 | holds |
| Narrowband noise, radius | 0.98 | 300 | 279 | 6 | 279 | 0 (0.0%) | 0 | holds |

29 more cells without a gate are in the [appendix](#appendix). A tenth of all 25,532 windows also went through the author's code, with 0 different decisions. For the two decisive cells, green
and magenta at moderate strength on still faces, I later sent all 600 windows through it: again 300 of 300 and 300 of 300 (added later).

### What this says

- **The head cannot tell blood from green light.** One wave at one strength (0.3% RMS) on the same 300 faces is read 300 times in the colour of blood, 299 times in green, 297 times in magenta, never in
  white. The haemoglobin features ask for red, green and blue in step and for a swing along the green axis. A green lamp gives them that as well as blood does. Magenta passes too, because the
  green excess is squared and less green counts like more.
- **A tilt of 5% is enough.** At moderate strength v0.12 then reads 95 of 100 still faces, v0.4 7. A weak screen that pulses between two random colours is read in 160 of 300 windows, v0.4 reads 94.
- **The open door is the waived gate.** v0.4 refuses windows whose regions move together (`common > 0.90`). A release ignores this. On still faces all 905 added readings missed only that gate.
- **White light is harmless.** 0 added in 2,672 windows, and the head alone never reads it. That includes the weak white overlay on real faces, where all 8 releases are right.
- **Noise is the strength of this head.** It accepts 0 of 5,072 new inputs of the author's own kinds, and 1,224 of those were its own decision. With more correlation between regions it accepts 0 of 1,800. Alone it
  reads 6 of 300 at the narrowest gated noise (2%) and 36 of 300 at radius 0.99, so it is not proof against a nearly pure tone. v0.4 already reads all of these.
- **v0.4 is no clean reference.** It reads 35 of 300 still faces without any lamp, 87 to 93% of the narrowband noise, and is wrong on 82% of real faces under moderate green light. v0.12 keeps every one of these
  readings. The next lock has to cover them.

## Participants, and what the numbers can carry

- 6 of 28 participants gained, at most 3 readings each. Without the one who gained most, 9 remain. Nobody lost.
- All 12 releases come from two of the four folds. Those two also hold 38 of the 46 right candidates, so this is where the chances were.
- 12 of 12 right means at least 73.5% with 95% confidence. Counted by person, 6 of 6, it is 54%.
- **On originals the head adds no visible accuracy.** 29 of 31 admitted candidates were right before the head saw them. Ten drawn at random would all be right 45% of the time.
- **0 of 3,118 rests on 326 decisions.** The admission rule stops the other 2,792 first. All 326 are smoothed noise or shuffled copies, the two kinds the head was trained on.

## What has to change

1. **Put light and narrowband noise into the lock.** Green and magenta tilts from 5% up, weak and moderate, on still faces, shuffled recordings and real faces, with 0 added accepts as the bar. The generators are in
   [`audit_v12.py`](audit_v12.py).
2. **Give every implanted training pulse a twin** with the same wave, strength and regions in the colour of light, labelled as no pulse. Today no negative has a steady rhythm, so rhythm in the right colour is enough.
3. **Bring back the upper spatial limit for releases.** It is one line. It keeps 10 of the 12 releases, all right (155 instead of 157), and takes the added readings on still faces from 905 to 0. **It is not enough.** On
   recordings 135 of 262 (shuffled) and 158 of 271 (real faces) added readings remain, and seven cells stay severe. It also teaches the head nothing: on still faces it withholds all 197 waves in the colour of blood as
   well. I picked this rule after the outcome was known, so it needs its own lock and trial id.
4. **Expect a limit.** Light in exactly the colour of blood cannot be told from a pulse on the face alone. That takes a patch that is not skin, and `d3160d7` shows how such a patch can fail.

## To correct in the v0.12 README

| Statement | Finding |
|---|---|
| "every locked falsifiable prediction held" | The lock predicted 0 of 1,000 on the fresh suite "total and standalone". The total was 2. The scorecard drops the word "total" and says HELD. The gate itself passed |
| "`15` of those `27` sit between `real`'s calibration level and `noise`'s" | 7 do. The other 8 lie below the level of the wrong FIT picks too, so dropping the noise level would release at most 7 more |
| 6 earlier candidates in the ledger entry | v0.11 was scored on the same people and is missing from the ledger copy. The right number is 7 |
| Limits | Periodic light and narrowband noise are not named, although `382ef87` and `b6e6284` had reported this hole for D6 and `browser-v1` |

The brief also names `v12/MANIFEST.md`. There is none, the README is the preregistration.

## Where my predictions were wrong

- **v0.4 is worse than I thought.** Still faces without a lamp 12% (expected 0 to 2). Warm and cool light up to 31% on still faces and 48% on real ones (0 to 3). Green light on real faces 82% and 40% (40 to 60, 10 to 25).
  Narrowband noise 87 to 93% (40 to 75). At correlation 0.9 it reads none (5 to 25).
- **Warm and cool light** at moderate strength fools the head alone in 13 to 16% of recordings (0 to 1) and adds 1.5 to 2.3% (0 to 1).
- **Weak light** on still faces passes the head more often than expected: green 86% (55 to 85), magenta 79% (30 to 70).
- **Shuffled recordings under moderate green light:** 17% added (20 to 45), because v0.4 already reads most of them.
- **The repair** brings moderate light below 5% on still faces only. On recordings 6.8 to 9.1% remain.

The expected verdict, HOLD because of green and magenta light, was right. So were all predictions about order, leakage, counts, judge and participants.

## Limits of this audit

- The lamp was laid over the colour means of the regions, not over the video. No new encoding, no camera, no person in front of a lamp.
- How often such light falls on a user is not known. Two lamps that differ only in warmth mostly cancel in the POS trace (see the warm and cool cells). A source that is a little greener than the room does not, for example a
  green picture on a screen or sun through leaves.
- Movement, chewing, slow hearts and other cameras were not tested.
- FIT has now been scored by eight candidates. Nothing here says how v0.12 does on new people.

## Deviations from the plan

- The plan said one process at a time. I ran up to three chains of two processes through `qex`.
- C1 and C4 read only this repository and already ran while I rehearsed the harness.
- The rehearsal ran the locked training code on 28 invented people. Its heads met three light cells. The real head did not run before `fc7f782`.
- After the freeze I added the option `--every`, to send more windows through the author's code. Nothing else in the harness changed.

## Reproduce

Python 3.9 and NumPy 1.26.4, safetensors 0.5.3 for the author's code. The held folder will be deleted. Whatever needs its checkpoints can then only be run again after a new trial at `2360bab`. All counts are in [`counts.json`](counts.json).

```sh
python v12_audit/audit_v12.py selftest --source <clean clone at 2360bab>         # 11 tests on invented data, about 6 s
python v12_audit/audit_v12.py swap --source <clone> --binary <v12> --group 0     # leakage, groups 0 to 3
python v12_audit/audit_v12.py attack <held folder> --group LS --source <clone>   # one group of the red team
python v12_audit/audit_v12.py check v12_audit/AUDIT_REPORT.md v12_audit/counts.json   # tables against counts
python ratchet/ratchet.py verify --anchor 657ffef
```

## Appendix

### Real faces under a lamp, right and bad readings

518 windows per cell. Without a lamp v0.4 gives 145 right and 6 bad readings, v0.12 157 and 6.

| Lamp | v0.4 right / bad | v0.12 right / bad | Releases | Right / bad among them |
|---|---:|---:|---:|---:|
| white weak | 125 / 11 | 133 / 11 | 8 | 8 / 0 |
| white moderate | 75 / 10 | 77 / 10 | 2 | 2 / 0 |
| warm weak | 127 / 56 | 136 / 56 | 9 | 9 / 0 |
| warm moderate | 34 / 247 | 35 / 255 | 9 | 1 / 8 |
| cool weak | 122 / 40 | 127 / 41 | 6 | 5 / 1 |
| cool moderate | 35 / 221 | 37 / 231 | 12 | 2 / 10 |
| green weak | 70 / 208 | 74 / 253 | 49 | 4 / 45 |
| green moderate | 0 / 423 | 0 / 506 | 83 | 0 / 83 |
| magenta weak | 69 / 248 | 70 / 289 | 42 | 1 / 41 |
| magenta moderate | 0 / 433 | 0 / 516 | 83 | 0 / 83 |

### Cells without a gate

| Input | Cell | Windows | v0.4 bad | Head alone bad | v0.12 bad | Added | After repair | Result |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Author's kinds, new seeds | smix30 | 1000 | 434 | 0 | 434 | 0 (0.0%) | 0 | reported |
| Author's kinds, new seeds | smix50 | 1000 | 494 | 0 | 494 | 0 (0.0%) | 0 | reported |
| Author's kinds, new seeds | smix60 | 1000 | 496 | 0 | 496 | 0 (0.0%) | 0 | reported |
| Author's kinds, new seeds | shuffle 1 | 518 | 112 | 0 | 112 | 0 (0.0%) | 0 | reported |
| Author's kinds, new seeds | shuffle 2 | 518 | 103 | 0 | 103 | 0 (0.0%) | 0 | reported |
| Author's kinds, new seeds | shuffle 3 | 518 | 99 | 0 | 99 | 0 (0.0%) | 0 | reported |
| Author's kinds, new seeds | shuffle 4 | 518 | 109 | 0 | 109 | 0 (0.0%) | 0 | reported |
| Still face, green tilt | 5% weak | 100 | 24 | 11 | 32 | 8 (8.0%) | 0 | reported |
| Still face, green tilt | 10% weak | 100 | 35 | 38 | 55 | 20 (20.0%) | 0 | reported |
| Still face, green tilt | 15% weak | 100 | 42 | 49 | 73 | 31 (31.0%) | 0 | reported |
| Still face, green tilt | 20% weak | 100 | 35 | 67 | 82 | 47 (47.0%) | 0 | reported |
| Still face, green tilt | 25% weak | 100 | 41 | 69 | 85 | 44 (44.0%) | 0 | reported |
| Still face, green tilt | 5% moderate | 100 | 7 | 91 | 95 | 88 (88.0%) | 0 | reported |
| Still face, green tilt | 10% moderate | 100 | 9 | 99 | 100 | 91 (91.0%) | 0 | reported |
| Still face, green tilt | 15% moderate | 100 | 10 | 100 | 100 | 90 (90.0%) | 0 | reported |
| Still face, green tilt | 20% moderate | 100 | 10 | 100 | 100 | 90 (90.0%) | 0 | reported |
| Still face, green tilt | 25% moderate | 100 | 8 | 100 | 100 | 92 (92.0%) | 0 | reported |
| Still face, screen | random colours weak | 300 | 94 | 116 | 160 | 66 (22.0%) | 0 | reported |
| Still face, one wave | blood | 300 | 103 | 300 | 300 | 197 (65.7%) | 0 | reported |
| Still face, one wave | green | 300 | 102 | 299 | 300 | 198 (66.0%) | 0 | reported |
| Still face, one wave | magenta | 300 | 98 | 297 | 299 | 201 (67.0%) | 0 | reported |
| Still face, one wave | white | 300 | 3 | 0 | 3 | 0 (0.0%) | 0 | reported |
| Other noise | 5 frames | 200 | 73 | 0 | 73 | 0 (0.0%) | 0 | reported |
| Other noise | 7 frames | 200 | 86 | 0 | 86 | 0 (0.0%) | 0 | reported |
| Other noise | 13 frames | 200 | 86 | 0 | 86 | 0 (0.0%) | 0 | reported |
| Other noise | 17 frames | 200 | 40 | 0 | 40 | 0 (0.0%) | 0 | reported |
| Other noise | Gaussian | 200 | 85 | 0 | 85 | 0 (0.0%) | 0 | reported |
| Other noise | AR(2) 0.99 | 300 | 272 | 36 | 272 | 0 (0.0%) | 0 | reported |
| Other noise | shared between colours | 300 | 152 | 0 | 152 | 0 (0.0%) | 0 | reported |

In the four rows "one wave" every reading is counted. In the colour of blood it is a right one.
