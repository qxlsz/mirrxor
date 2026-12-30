# Audit report · v0.13 release head (`663b576`, results `522c71d`)

**Verdict: REJECTED CONFIRMED. CLEANUP CLEARED.**

Every published number comes back, nothing leaks, and the judge's report is byte-identical to `0b123590…`. v0.13 releases no reading. **v0.4 stays the baseline**: 158 readings, 145 of 672 within
5 BPM, 6 over 10 BPM, 23 of 28 participants.

The reason given for the zero is only part of it. Green light does overlap with blood, but without the green twins just 1 of 35 right picks would stand clear. I found no coding error either.
The trained heads are too weak at the top: no common threshold gives five right releases while the author's own gates hold.

**For v0.14:** the proposed hard colour vetoes would do harm. They keep 15 of 35 right picks and let 61% of weak green light pass. Blood in these videos is bluer than the recipe assumes. Its colour is close to
that of cyan light, and face colour can hardly separate the two. A background patch is the obvious next signal, but the FIT files hold none.

The held folder `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v13-zhX1pZHe` is no longer needed, the training worker can delete it. I only read it: 561 files, same names, sizes, times and contents before and after.

| Rule of the [plan](AUDIT_PLAN.md) | Result |
|---|---|
| **X1** Order: lock first, code unchanged | holds |
| **X2** Privacy, only the 28 FIT participants | holds |
| **X3** No leakage | holds |
| **X4** Every decision and published count | holds, 0 differences |
| **X5** Judge `657ffef`, report byte-identical | holds |
| **X6** Red team | holds, 0 differences. 76 of 76 cells pass, 0 severe, as published |

| Cause of the zero | Applies | Evidence |
|---|---|---|
| **K1** Coding error | no | Code equals formulas to 4·10⁻¹². No flipped sign, no scaling error (at most 3% of right picks reach a limit), and the extra 0.35 on the lamp level changes nothing |
| **K2** Twins with a wrong label | no | None in the top 1% of the lamp twins, none among 870 rows |
| **K3** Threshold too strict | no | Best common shift with every gate intact: 2 right releases |
| **K4** Green overlap | no | 0 of 35 right picks stand clear of all false inputs, 1 without the green twins, 2 without any lamp |

So it is neither a bug nor, by the rule I had locked, a fundamental limit of green light. None of my four explanations is enough on its own.

Plan (`c2ea985`) and harness (`f96e28b`) were pushed before any file in the held folder was opened. Builder: the `v13-blood` worker, another AI model. Auditor: Claude Opus 5.6. No human review. No model was fitted on FIT, no holdout or
video was touched. This is development evidence, not a clinical claim.

## Why nothing was released

A **right pick** is a usable window where v0.4 is silent, the head is allowed to decide, and the proposed rate is within 5 BPM of the contact sensor. There are 35, from 13 people.
Scores and thresholds are logits.

**One change at a time, on the stored heads:**

| Change | Right picks released | Side effect |
|---|---:|---|
| As stored | 0 | |
| Lamp level without its extra 0.35 | 0 | |
| Thresholds without the lamp pool | 1 | |
| Same threshold rule, applied to the final heads | 1 | fold0 falls from 6.42 to 3.05, fold1 rises from 4.03 to 5.22 |
| All thresholds 1.5 lower | 2 | none. At 2.0 lower, slow hearts pass |
| Thresholds of v0.12 ¹ | 3 | 1 of 76 cells fails, none severe |
| All thresholds 2.75 lower | 6 | 9 cells fail, the head reads 4 noise inputs |
| Same pulses in the training's blood colour ¹ | 0 | |
| *v0.12 itself, with the same admission rule (`825e88a`)* | *10* | *7 cells severe in that audit* |

¹ Added after the locked results were known.

**Eight kinds of false input each block the yield alone.** The table shows how many right picks stand clear if only this kind has to be held to 1% (wrong picks: to none).

| Right picks clear | Kind |
|---|---|
| 0 to 3 | screens greener than white 0 · green lamp 1 · green tilt 1 · cyan lamp 1 · slow hearts 1 · shuffled copies 2 · other screens 2 · narrowband noise 3 |
| 8 to 25 | wrong picks 8 · blue 8 · warm 8 · yellow 8 · cool 10 · white 15 · magenta 15 · smoothed noise 16 · red 25 |

- **Even ideal pulses fail.** Of the author's own implanted pulses 68 of 1,286 pass (5%). In fold0, which holds 18 of the 35 right picks, it is 0 of 350. The head reads 0 of 600 clean tones.
- **On average the heads rate green light above the right picks.** Mean distance to the threshold: moderate green −3.4, weak green −4.1, right picks −5.7.
- **Rhythm cannot help.** All 17 rhythm features favour the green lamp (AUC 0.11 to 0.29), because a lamp is steadier than a heart.
- **Colour points the wrong way.** Against a green lamp of equal strength on the same face, 8 of 10 colour features favour the lamp. No sign is flipped. The recipe expects another blood, see below, and a lamp's colours swing in step more cleanly.
- **The threshold rule is unstable.** It extrapolates the highest false score. On people the final heads never saw, the same rule gives 3.05 instead of 6.42 in fold0, 3.48 instead of 5.59 in fold2 and 5.22 instead of 4.03 in fold1.
- **The green twins do fill the lamp pool's top**: 62% of the top 1%, then cyan with 31%. This part of the author's account is right.

Which change since v0.12 weakened the heads cannot be told. Twelve new features, four dropped ones, the lamp twins, the batch and the calibration all changed at once, and a second fit on FIT is not allowed.

## The colour of blood in these videos

| | Red / green | Blue / green |
|---|---:|---:|
| Implanted training pulses | 0.20 to 0.45 | 0.18 to 0.55 |
| Green lamp of the red team | 0.54 | 0.54 |
| Cyan lamp of the red team | 0.33 | 1.00 |
| **Real pulses, original video** (161 windows, middle half) | **0.27** (0.16 to 0.42) | **0.81** (0.57 to 1.01) |
| **Real pulses, compressed** (263 windows, middle half) | **0.58** (0.36 to 0.84) | **1.03** (0.78 to 1.29) |

Measured against the contact trace, on windows chosen without v0.4 ¹. On invented people the method gives back the colour that was put in. A second way, with green as reference
on the windows v0.4 reads correctly, gives blue/green 0.73 and 0.89.

- Only 3.5% of real pulses have a colour the training calls blood. 54% of the right ones lie nearer to the cyan twins, which are labelled *no pulse* ¹.
- **This did not cause the zero.** I gave the same real pulses the training's colour: still 0 of 180 pass. The mismatch costs about 0.2 to 0.3 ¹.
- **It opened another hole.** In pure green, 29 of the 180 pass ¹, because greener always counts as more pulse-like. A pure green lamp at moderate strength is read by the head alone in 30 to 33% of recordings, against
  1 to 2% for the green lamp in the red team. It adds bad readings in 1.9 and 2.3% of windows. The author's limit for moderate green is 2%, so with this colour in the list the red team would not have passed.

## What this means for v0.14

**Can the face alone reject a lamp?** A lamp as strong as the pulse, on the same face, judged by colour only. Better of two measures: red/green, or distance from other people's measured blood ¹.

| Lamp | Real pulses kept if 1% of lamps pass | if 5% pass |
|---|---:|---:|
| Red, magenta | 96 to 97% | 99% |
| White, blue, warm, cool | 82 to 93% | 89 to 99% |
| **Green `[0.7, 1.3, 0.7]`**, yellow-green | **44%** | **73%** |
| Pure green `[0.2, 1.3, 0.2]` | 13% | 27% |
| **Cyan `[0.4, 1.2, 1.2]`** | **6%** | **23%** |

Rejecting the green lamp is not impossible, but at 1% it costs more than half of the pulses. Cyan is out of reach by colour.

| Option in the brief | Finding |
|---|---|
| **(a)** Background, or more places on the face | **Light in the colour of blood needs a signal beyond face colour. Background is the untested candidate, and the files hold none.** Each window holds 598 frames × 15 regions × 3 colours, and all 15 regions lie on the face: forehead, two cheeks, and four cells of each. A patch needs a new extraction from the 28 videos (this trial's took 8.4 minutes) under its own lock. **The 12 cells are an unused weak cue:** blood swings less evenly over the face than a lamp. AUC 0.77 against a lamp that is flat in each region, 0.70 against one that varies |
| **(b)** Calibrate on lamps that do not overlap | **Does not help alone.** 1 of 35 without green, 2 without any lamp. And the overlap is with cyan more than with green |
| **(c)** Fix a concrete bug | **There is none in the code.** Three mistakes in the recipe are worth fixing: blood's colour, one-sided colour features, a threshold that hangs on the highest false score. None of them alone brings the yield back |

**Recommendations**

1. **Do not lock the proposed hard vetoes.** They stop moderate light well (at most 1.3% passes, pure green 24 to 27%). But they drop 57% of the right picks, mainly through the demand that blue swings less than green, which alone drops 43%.
   Red margin and strength limits alone keep 83%, but let 80% of weak cyan light pass ¹.
2. **Extract a non-skin patch first**, with its own lock and a stop rule. Nothing here shows that it will work on these videos. `d3160d7` shows how such a patch can fail: even a black one switched checks off.
3. **Measure blood's colour from other participants, on both sides**, instead of assuming a direction. Expect less from compressed video, where the pulse is closer to white.
4. **Use gates that a silent head cannot pass.** The 76 cells and "positives exact" both can: v0.4 alone gets 76 of 76. Ask the head alone to read the tones, and put a pulse in blood's colour beside every lamp. Add pure green light.
5. **Change one thing at a time**, or lock the ablation into the one witnessed run.

## Counts

A second implementation, written from the formulas and sharing no code with `v13_blood/` or `pulse/`, scored everything again.

| Checked | Inputs or values | Differences |
|---|---:|---:|
| Scheduled FIT windows: label, usable, v0.4, v0.13, head alone, admitted, missed gates, rate | 672 | **0** |
| Locked controls, seeds 0–99 | 1,300 | **0** |
| Fresh controls, seeds 1310000–1310099 | 1,600 | **0** |
| `smix` on the seeds of v0.11 | 300 | **0** |
| Shuffled copies of the FIT windows | 518 | **0** |
| Red team, 76 cells rebuilt with my own generators | 27,776 | **0** |
| Values in `counts.json`: 502 counts and gates, 100 fold records, 693 red-team values | 1,295 | **0** |
| Rows and cells in the tables of `RESULTS.md`, sections 1 to 3 | 32 | **0** |

Head scores agree to 0.00001. Standalone the head reads 0 of 672 windows, 0 of 3,118 negatives and 0 of 600 tones. The 0 of 3,118 rests on 306 decisions, the admission rule stops the others. The nearest one is 2.0 below its threshold.

## Order, privacy, leakage and judge

- **Order.** GitHub's push log has the lock at 08:21:31 UTC and the results at 08:40:03, no forced push. First FIT file 0.4 minutes after the lock, first checkpoint 10.8, scores 11.8, red team 17.0. The queue holds one extraction, one trial and
  one red-team run, each started once. Only `RESULTS.md`, `counts.json` and `evidence/` came after the lock, nothing outside `v13_blood/` changed.
- **Privacy.** 18 tracked files, none with rows, participant IDs, FIT-trained weights or video. The cache has the 28 FIT ranks and nobody else. Author and committer are `qxlsz <qxlsz@users.noreply.github.com>` on both commits.
- **Trainer.** `head.blood` rebuilds to the pinned binary byte for byte (`885b699b…`). Each checkpoint holds its nine arrays and no other byte.
- **Rankers.** A ridge ranker leaves a zero gradient on exactly its training rows. For all five it is 7,239 to 24,210 times smaller on the declared people than with any one person added or removed. Same digests as in v0.9 to v0.12.
- **Heads and thresholds, on invented people.** I replaced all data of one group. The fold that holds it out stayed the same bit for bit, the other four models changed, for each of the four groups. The impurity of v0.12 is repaired: rows that train an
  inner head no longer depend on the group it calibrates.
- **Judge.** All 169 files equal `657ffef`. `verify --anchor 657ffef` passes with 9 entries, 8 outcomes recomputed. 42 ratchet and 107 audit tests pass. The locked audit in an empty folder gives
  `0b123590b13974d1613decf83bacb3054fe9913aef3dd4b92ce3631ab5618193`. The entry `73681987…` follows from its parts: 14 of 15 gates, failed `overall_yield_gain`.

## To correct in `RESULTS.md`

| Statement | Finding |
|---|---|
| Weak green twins compressed the scores and pinned the lamp level above every withheld real pulse (section 5, item 1) | The lamp level alone does stop all 35. But lamps set only two of five thresholds, and without them 1 pick is released. The effect on training was never tested |
| The green lamp is "8° from" blood | From an assumed blood. 3.5% of real pulses have that colour |
| A lamp "saturates every temporal, spectral, phase, and sub-window consensus feature at `+4σ`" (item 2) | Mean +1.5. 0.6% of the values reach +4, at most 2 of the 17 features in one window |
| Hard vetoes are "required" and "the direct falsifiable path forward" (items 2 and 3) | They keep 43% of the right picks and pass 61% of weak green light |
| Tone scores of "~3.3–4.3" (section 2, note 2) | 1.35 to 4.18, median 3.35 |
| Loss of v0.12 "0.205" (item 1) | That is the highest of five. They run from 0.183 to 0.205 |
| v0.12 columns in section 3 | Other windows than those of v0.13, since they come from my seeds. The table should say so |
| Six earlier candidates in the ledger entry | Eight. v0.11 and v0.12 are missing from its copy |

## Where I was wrong

- **"The scores fell too"** (plan, item 2). They did not, at the median: 1.3, about where v0.12 was. The thresholds rose and the best scores shrank.
- **Blood's colour.** I expected blue/green 0.45 to 0.75 and red/green 0.35 to 0.55, and an AUC of at most 0.75 against green. Red/green alone reaches 0.89.
- **The vetoes.** I expected them to keep at least 85% of right picks. They keep 43%.
- **Reversed features.** I expected two to five against green. It is 8 of 12.
- **Recordings that reach the head:** 64 and 71%, not 30 to 60. **First release** at a shift of 0.75, not 1 to 2. **Implanted pulses:** 5.3%, just above my 5%. **On-face cue against a varying lamp:** 0.70, not at most 0.6.
- **Threshold rule on the final heads:** 3.4 and 2.1 lower in fold0 and fold2 (expected 1 to 3), but 1.2 higher in fold1 (expected within 1). **Lamp level without green twins, on invented people:** 0.2 to 0.8 lower, not 0.5 to 1.5.
- **The rehearsal on invented people says nothing about FIT.** v0.13 releases 1 of 322 right picks there. But so does v0.12's own code, 3 of 322, though it released 12 on FIT. Without green twins it is 9, without any lamp 14,
  with corrected blood colours 2 of 142. I use none of this as evidence for a cause.

My other predictions held, among them the verdict and that green light alone does not explain the zero.

## Limits

- The four pool levels behind each threshold cannot be computed again without a second fit. They rest on the witnessed run, the digests and the leakage test.
- 35 right picks from 13 people are few. The tables on causes and on v0.14 describe these people and choose nothing for use. FIT has now been scored by nine candidates.
- The lamps were laid over the region colours, not over video. How real lamps spread over a face is not known, so the on-face cue may be weaker or stronger.
- Blood's colour was measured on this one webcam set. Another camera can differ.

## Deviations from the plan

- `order` ran twice. The first call stopped, because my own queue jobs name the held folder. I then left them out of the queue log. The harness did not change.
- The harness also splits scores by feature group and leaves out one kind at a time. The plan does not mention this. Both were in the frozen commit.
- [`added_later.py`](added_later.py) was written after the locked results were known. Everything from it carries the mark ¹ or stands in the paragraph on invented people. It decides none of the rules above.
  Its commands `colour` and `bars` ran twice, the second time with more output and the same earlier numbers.
- "Other people's measured blood" is two medians and two spreads, taken from the FIT participants other than the one being scored. Nothing else was estimated on FIT.

## Reproduce

Python 3.9, NumPy 1.26.4, safetensors 0.5.3 for the author's code. Whatever needs the held folder can only run again after a new trial at `663b576`. All numbers are in [`counts.json`](counts.json).

```sh
python v13_audit/audit_v13.py selftest --source <clean clone at 663b576>            # 8 tests on invented data, 6 s. 16 of 16 planted defects noticed
python v13_audit/audit_v13.py swap --source <clone> --binary <v13> --group 0        # leakage, groups 0 to 3
python v13_audit/audit_v13.py redteam <held folder> --mine <private folder> --group LP
python v13_audit/audit_v13.py why <held folder> --mine <private folder>             # after score, redteam and twins
python v13_audit/added_later.py contact <held folder>                               # colour of blood against the contact trace
```
