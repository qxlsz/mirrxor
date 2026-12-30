# Audit report · v0.14 release head with a background patch (`a2c5054`, results `b276673`)

**Verdict: REJECTED CONFIRMED. CLEANUP CLEARED.**

Every published number comes back, nothing leaks, and the judge's report is byte-identical to `33641d3c…`. v0.14 releases no reading. **v0.4 stays the baseline**: 158 readings, 145 of 672 within
5 BPM, 6 over 10 BPM, 23 of 28 participants.

**The patch is clean, but not independent.** I found no blood, no missed skin and no person in it. In 23% of windows it is unsteady. And in 9 of the 46 right picks face and wall swing together at the heart rate, apparently because the whole
picture gets brighter and darker.

**v0.15 as proposed is not worth a lock.** v0.12's head behind the wall veto keeps 10 of its 12 releases, all right. But the veto stops right picks almost three times as often as chance would, and weak coloured light in a lit room still
fools it on still faces. If the lamp misses the wall, everything passes as in v0.12.

**The wall is worth far more on v0.4's own readings** ¹. Under moderate green, magenta or cyan light v0.4 is wrong in 82% of recordings, and the proposal leaves that untouched. One wall rule for *every* reading brings it to 5% if the wall
gets 6% of the light on the face, and to 2% at 12%. It costs 3 right readings of v0.4, v0.12's head adds 8, and the locked judge would pass it. That is the version I would lock, on new people.

The held folder `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v14-YWYmo9Ec` is no longer needed, the training worker can delete it. I only read it: 648 files, same names, sizes, times and contents before and after.

| Rule of the [plan](AUDIT_PLAN.md) | Result |
|---|---|
| **X1** Order: lock first, code unchanged | holds |
| **X2** Privacy, only the 28 FIT participants | holds |
| **X3** No leakage | holds |
| **X4** Every decision and published count, 518 of 518 patches included | holds, 0 differences |
| **X5** Judge `657ffef`, report byte-identical | holds |
| **X6** Red team | holds, 0 differences |
| **G1** The patch carries blood | no. 1.5% of the face's pulse, 95% interval −0.55 to 5.52 |
| **G2** It shows people | no. 0 of 171 windows with even 1% |
| **G3** It is unsteady | **yes**, 121 of 518 windows |
| **G4** People in it matter | no |
| **Y1** At least 8 of 12 releases survive, none wrong | holds, 10 of 12 |
| **Y2** No false vetoes beyond chance | **fails**, 14.1% against 5.0%. Limit: 5 points |
| **Y3** Gates for lamps in a lit room | **fails**, 1 of 4 passes |

Plan (`2a5de14`) and harness (`464976a`) were pushed before any file in the held folder was opened. Builder: the `v14-blood` worker, another AI model. Auditor: Claude Opus 5.6. No human review. Development evidence on 28 people, not a clinical claim.
¹ marks checks added after the locked results were known. They are in [`added_later.py`](added_later.py) and decide none of the rules above.

## v0.12's head behind the wall

A **right pick** is a usable window where v0.4 is silent, the head may decide, and the proposed rate is within 5 BPM of the contact sensor. There are 46, from 15 people. The **wall share** is the relative swing of the light on the wall,
divided by that on the face. At a desk it is thought to be about 6% (`d3160d7`), and nobody has measured it.

v0.12's checkpoints had been deleted. The one replay the coordinator allowed gave all five published digests, so this is v0.12 itself: 157 within 5 BPM, 12 releases.

| v0.12's head with … | FIT | Bad readings added, still faces, lit room (8,400) | Still faces, laptop wall (8,400) | Recordings, lit room (14,504) | Recordings, laptop wall (10,360) | Gates passed |
|---|---:|---:|---:|---:|---:|---:|
| nothing | +12 | 4,341 | 4,357 | 1,344 | 1,089 | 4 of 12 |
| **frozen wall veto (the proposal)** | **+10** | **55** | **731** | **101** | **207** | **7 of 12** |
| v0.4's spatial limit `common <= 0.90` | +10 | 0 | 0 | 843 | 679 | 7 of 12 |
| both | +8 | 0 | 0 | 64 | 141 | 11 of 12 |
| coherence veto and spatial limit | +8 | 0 | 0 | 75 | 114 | 11 of 12 |

These are the author's own lamps and gates. No variant adds a wrong reading on FIT, and none reads any of the 3,118 negatives.

- **The two brakes complement each other.** On still faces all regions move alike, which the old limit stops alone. On recordings it needs the wall.
- **The last gate** asks the head to read 300 synthetic pulses. They also move the whole face alike, so the spatial limit refuses 191 of them.
- **The gain hangs by a thread** ¹. 3 of the 12 releases clear v0.12's own threshold by less than 0.02, 6 by less than 0.5. A tiny penalty decides.
- **v0.14's own head without its lamp threshold** would release 5, all right.

### How much light the veto stops

Percent of lamps stopped, among those v0.12's head reads. 518 recordings with their own walls, one lamp per recording, only the wall share changes. "Moderate" swings the face by 1 to 3%, "weak" by 0.1 to 1%.

| Lamp | misses the wall | 2% | 6% | 12% | 25% | 50% | 100% |
|---|---:|---:|---:|---:|---:|---:|---:|
| Green, moderate | **0** | 72 | 94 | 96 | 98 | 99 | 99 |
| Magenta, moderate | **1** | 75 | 95 | 97 | 98 | 100 | 100 |
| Cyan, moderate | **0** | 78 | 96 | 98 | 98 | 99 | 99 |
| Green, weak | **3** | 28 | 82 | 91 | 94 | 96 | 98 |
| Magenta, weak | **1** | 39 | 80 | 94 | 97 | 97 | 96 |
| Cyan, weak | **3** | 40 | 83 | 92 | 97 | 98 | 98 |
| White | v0.12's head never reads it | | | | | | |
| *Green, moderate, somebody moves behind* | *0* | *1* | *12* | *41* | *80* | *97* | *99* |

- **What counts is the swing of the wall itself.** On recordings the coherence test notices 90% of lamps that swing the wall by 0.08 to 0.16%, 59% at 0.02 to 0.04%, 32% at 0.01 to 0.02%. 0.1% is a seventh of a grey level.
- **A lamp that misses the wall:** the proposal reads 285 more still faces of 300 under green light than v0.4, 295 under magenta and 272 under cyan, exactly like v0.12. The author's "zero D7 hole" is true and says something else: a wall never makes the score *higher*.
- **Movement behind the person blinds the veto** at a desk. The red team has movement or a lamp, never both.
- **Light as weak as these pulses mostly stays invisible.** I laid each face's own swing over its wall. At a share of 6% the test noticed 8 of 46, at 100% only 22. Even without any noise on the wall 26 could not be noticed ¹, because the pulse is too faint in pieces of 2.5 s.

## One wall rule for every reading ¹

The proposal checks releases only. v0.4 keeps every reading, also the ones that show the lamp. The red team hides this, since it counts *added* bad readings. All bad readings on 518 recordings:

| Lamp | v0.4 today | v0.15 as proposed, share 12% | One rule, 2% | 6% | 12% | 25% | misses the wall |
|---|---:|---:|---:|---:|---:|---:|---:|
| Green, moderate | 425 | 436 | 126 | 28 | **15** | 8 | 464 |
| Magenta, moderate | 431 | 444 | 120 | 21 | **9** | 7 | 457 |
| Cyan, moderate | 422 | 429 | 115 | 25 | **7** | 8 | 465 |
| Green, weak | 207 | 214 | 189 | 104 | **72** | 58 | 225 |
| Magenta, weak | 250 | 254 | 210 | 131 | **82** | 56 | 276 |
| Cyan, weak | 238 | 247 | 198 | 108 | **72** | 59 | 261 |

On still faces the rule leaves no bad reading of 900 under moderate light at a share of 12%, where v0.4 has 48, and 187 under weak light, where v0.4 has 361.

**The rule:** withhold any reading, v0.4's or the head's, if face and wall agree at its rate with a coherence of 0.694 or more. Independent walls get there once in 100, by formula. No weight and no number comes from FIT. Releases also keep the spatial limit.

| FIT, accepted / within 5 / over 10 | v0.4 | One rule |
|---|---:|---:|
| Original | 101 / 95 / 1 | 105 / 99 / 1 |
| CRF 28 | 53 / 49 / 3 | 54 / 50 / 3 |
| CRF 43 | 4 / 1 / 2 | 4 / 1 / 2 |
| All, participants | 158 / 145 / 6, 23 | **163 / 150 / 6, 24** |

It loses 3 of v0.4's 145 right readings and wins 8. "No v0.4 reading may be lost" was the author's own rule. The ratchet compares counts per encode, and in a private what-if the locked judge passed all 15 gates. Nothing was recorded.

## What to do about v0.15

**Do not lock it as proposed. Do not spend another trial on FIT either**, because the outcome there is now known. If there is a v0.15, I would lock this:

1. v0.12's five checkpoints by digest, nothing trained. v0.14's head is not needed.
2. One wall rule for every reading, as above. The spatial limit for releases.
3. No lamp in any threshold of the face head.
4. People nobody has scored, and at least one real lamp in front of a real wall.

**It fails if** one encode loses right readings against v0.4, or if more than 8% of windows are wrong under moderate green, magenta or cyan light at a wall share of 6%, or more than 5% at 12% or above. Here it was 5% and 2%, against 82% today.

| Cell to lock beforehand | Why | Today, one rule |
|---|---|---|
| Lamp that misses the wall, every colour | No wall rule can help. The plan has to accept it in writing or bring another signal | 89% of recordings wrong, moderate |
| Lamp and movement behind the person together | Missing in v0.14 | 58% wrong at 12%, 30% at 25% |
| Weak light, near the strength of a pulse | Hardest case at a desk | 22% wrong at 6%, 15% at 12% |
| Lamp through pixels *and* encoder | The red team lays light over finished traces | next section |
| Right readings with their own wall and with walls of others | Shows shared light. v0.14 only tried disturbances of its own making | 20% against 2% on right picks |
| Real walls with mains flicker | Synthetic walls are too calm | 181 of 518 windows here |
| *All* bad readings, not only added ones | "0 added" can hide 425 | |
| A pulse beside every lamp | A head that never reads passes 10 of the 12 gates | |

I also tried two repairs of the veto that do **not** help ¹. A patch without people changes nothing, since there are none in it. Judging the wall by its colour swing cuts false vetoes on right picks from 9 to 2, but still loses 2 of the 12 releases.

## Is the patch really background?

Yes, but it is not independent of the face. I fetched the 28 public videos again, extracted all 84 encodes with my own code, and deleted each video at once. The held patches come back to 3·10⁻¹⁴ grey levels, flags included.

| Question | Finding |
|---|---|
| People, neck, clothes | None. Apple's person segmentation finds no person on even 1% of the patch in any of 171 original windows. Only 0.4% of the tiles hold more than 1% of one. Control: the middle of the face lies on a person in 100% |
| Skin the rule missed | None. The rule itself knows these people: 95% of their forehead and cheek regions count as skin |
| Blood | Not detectable. Windows that lock to the contact sensor: 0.6%, chance is 1% |
| Pixels that come and go | Harmless. A fixed set of pixels has the same noise and changes no coherence veto on right picks |
| Steadiness | 121 of 518 windows drift by over 5% or step by over 1%, in 21 people. 65 of them have mains flicker: 100 Hz light that shows up as 10 Hz at 30 frames per second, in 181 windows of 10 people ¹ |
| Independence from the face | **Not given.** Away from the pulse, face and wall agree beyond the limit in 10% of cases, with walls of other people in 1.5% |

**Why right picks are vetoed** ¹. In 11 of 174 right windows (8 people) face and wall agree beyond the limit at the heart rate. The contact rate there fits the same person's other windows, so it is the heart and not a lamp. In all 8 of these windows
on original video at least 80% of the wall tiles swing in step with the face, no stronger near the person than far away. In 5 the clothes do the same. So the whole picture changes brightness. Exposure control or light in the room would both look like
this, and the files cannot tell which. A veto cannot tell it from a lamp either.

### Through pixels and encoder

I laid 896 lamps over the pixels of the original videos and encoded them again as the trial did. Lamps noticed by the coherence test, in brackets the same lamps laid over the traces:

| Swing of the wall (face, share) | No new encoding | CRF 28 | CRF 43 |
|---|---:|---:|---:|
| 0.03% (0.5%, 6%) | 63 (66) | **10 (74)** | 8 (67) |
| 0.06% (0.5%, 12%) | 81 (84) | **28 (88)** | 17 (78) |
| 0.12% (2%, 6%) | 95 (97) | 93 (99) | 59 (99) |
| 0.5% (2%, 25%) | 98 (98) | 96 (98) | 84 (100) |
| Swing that survives, median of all | 95% | 56% | 42% |

By chance it is about 8%. Compression wipes faint light off the wall. But it wipes it off the face too ¹: v0.12's head still reads 210 of 684 lamps at CRF 28 instead of 462, and 11 of 704 at CRF 43 instead of 474. Of these the veto stops 97% and 100%. So the
red team's shortcut did not flatter the proposal. Without a new encoding the one rule leaves 36 bad readings where v0.4 has 388, at CRF 28 58 instead of 277, at CRF 43 21 instead of 49.

## Why v0.14 released nothing

**The author's explanation is half right.** He says that faint lamps, down to 0.05% on the wall, drowned in the noise of a small group of walls and pushed the thresholds to 11.6 to 21.2. The noisy walls are real. The faint light is not the
reason. I scored his lamp twins with the final heads, on people they had never seen.

- Of the 19 highest lamps (top 1%) only **2** swing the wall by less than 0.1%. Leaving out all such lamps moves none of the four fold thresholds by more than 0.1.
- **What they share is the wall.** All 19 lie on real recordings, of 13 people, and 17 of them on walls that are noisier than usual ¹. None of the 1,175 synthetic lamps on calm walls is among them.
- Only without every lamp that swings its wall by less than 10 times the wall's own noise do the thresholds drop, in three of four folds, and then 4 right picks pass ¹.
- The threshold rule adds 2.8 to 6.0 on top of the highest lamp by extrapolation.
- 0.05% is not below the noise that counts. Near a lamp's rate a typical wall here swings by 0.02% on its own ¹. The 0.11% in the results is the noise over all frequencies.

His conclusion, to keep lamps out of the face threshold, is right all the same. On v0.14's own scores, v0.12's thresholds would have let 11 right picks pass and no wrong one. His second point, that training face and wall together weakened the
face head, cannot be tested without a second fit.

## Counts

A second implementation, written from the formulas and sharing no code with `v14_blood/` or `pulse/`, scored everything again.

| Checked | Inputs or values | Differences |
|---|---:|---:|
| Scheduled FIT windows: label, usable, v0.4, v0.14, head alone, admitted, missed gates, rate, valid wall pixels | 672 | **0** |
| Locked controls, seeds 0–99 | 1,300 | **0** |
| Fresh controls, seeds 1410000–1410099 | 1,600 | **0** |
| `smix` on the seeds of v0.11 | 300 | **0** |
| Shuffled copies of the FIT windows | 518 | **0** |
| Red team, rebuilt with my own generators | 48,754 | **0** |
| Values in `counts.json`: 539 counts and gates, 105 fold records, 1,085 red-team values | 1,729 | **0** |
| Rows in the tables of `RESULTS.md`, sections 1, 2, 3 and 5 | 20 | **0** |
| Encodes extracted again from the videos | 84 | **0** |

Head scores agree to 0.00001. Standalone the head reads 0 of 672 windows, 0 of 3,118 negatives and 0 of 600 tones. The 0 of 3,118 rests on 340 decisions, the admission rule stops the others.

The 30 features equal their formulas to 4·10⁻¹². No wall raised a score in 49,272 rows, and an absent, black or invalid wall counts as none. The numbers in section 5 of `RESULTS.md` hold as well. His 100 lamps have unknown seeds, and on mine the medians
come out within 6%.

## Order, privacy, leakage and judge

- **Order.** GitHub's push log has the lock at 12:17:00 UTC and the results at 12:34:23, no forced push. First FIT file 0.3 minutes after the lock, first checkpoint 9.3, scores 10.1, red team 14.9. One extraction, one trial and one red-team run in
  the queue, each started once. Only `RESULTS.md`, `counts.json` and `evidence/` came after the lock, nothing outside `v14_blood/` changed.
- **Privacy.** 19 tracked files, none with rows, participant IDs, wall traces, FIT-trained weights or video. The held folder has the 28 FIT ranks and nobody else. Author and committer are `qxlsz <qxlsz@users.noreply.github.com>` on both commits.
- **Trainer.** `head.blood` rebuilds to the pinned binary byte for byte (`e9c9ee74…`). Each checkpoint holds its nine arrays and no other byte.
- **Rankers.** A ridge ranker leaves a zero gradient on exactly its training rows. For all five it is 7,239 to 24,210 times smaller on the declared people than with any one person added or removed. Same digests as in v0.9 to v0.13.
- **Heads and thresholds, on invented people.** I replaced all data of one group, wall included. The fold that holds it out stayed the same bit for bit, the other four models changed, for each of the four groups. Rows that train an inner head do not depend on the group it calibrates.
- **Judge.** All 169 files equal `657ffef`. `verify --anchor 657ffef` passes with 9 entries. 42 ratchet and 107 audit tests pass. The locked audit in an empty folder gives `33641d3cf1a9fd1b70f5ecfc45284812798f1862c67bd2022464774901ce2b48`.
  The entry `38e1a76e…` follows from its parts: 14 of 15 gates, failed `overall_yield_gain`.

## To correct in `RESULTS.md`

| Statement | Finding |
|---|---|
| "Exact cause of the … threshold explosion": faint lamps, down to 0.05% (section 5, item 2) | Noisy real walls, yes. Faint light, no: 2 of the 19 highest lamps are under 0.1% |
| 0.05% is "2× to 60× below natural FIT background noise on a small subset of windows" | A narrow tone against noise of all frequencies. Near the lamp's rate the typical wall swings by 0.02% |
| Keeping v0.12's head intact preserves "+12 within-5 BPM on FIT" (item 3) | 10 of 12 behind the frozen veto, 8 with the spatial limit |
| "11 / 12 red-team gate groups" cleared | A head that never reads clears 10 |
| "100% real-FIT … passerby retention" | All 145 readings are v0.4's, which never looks at the wall |
| "Proving that moving backgrounds do not trigger false vetoes" | Shown for the author's own disturbances. Real walls stop 9 of 46 right picks by the coherence test, 2% would be chance |
| "Proving D7's … blind-wall defect is closed" | Closed only in the sense that a wall never raises the score |
| Tiles fixed over the window, so sway "cannot leak" (plan, section 3) | True here. But which pixels count is decided anew in every frame, and the patch is not steady in 23% of windows |

## Where I was wrong

- **People in the patch.** I expected clothes on over 5% of the patch in 40 to 80% of windows. There are none. The tiles are coarse, so the patch starts further out than the rule suggests.
- **The cause.** I expected at least 70% of the highest lamps to have a silent wall, and the thresholds to fall without the faint ones. It is 9 of 19, and they do not fall.
- **Shared light.** I expected at most 3 of 46 right picks over the limit and hardly any light shared away from the pulse. It is 9, and 10% of cases against 1.5%.
- **The curve.** The coherence test notices more than I thought: 72 to 75% at a share of 2% (expected 10 to 35), 93 to 95% at 6% (60 to 90), weak light 71 to 78% at 25% (40 to 65).
- **Faint pulses.** I expected a lamp as weak as the pulse to be noticed at a share of 0.2 to 0.5. For 24 of 46 it never is.
- **Encoder.** I expected 10 to 40 points fewer lamps noticed at CRF 28. For the two faintest it is 64 and 59. At CRF 43 I expected nothing above chance, but the strong lamp at 6% is still noticed in 59%.
- **Survivors.** 10 behind the frozen veto was within my 9 to 12. The coherence veto also keeps 10 and the strictest one 8. I expected at least 11 and 9.
- **Smaller misses.** Skin rule: 1 person with a region that mostly does not count, not 2 to 6. Drift over 5%: 6% of windows, not 10 to 30, but steps over 1% in 23%. v0.12's thresholds: 11 right picks, not 5 to 9. Median C8 away from the pulse: 0.08 higher than chance, not 0.05.

My other predictions held, among them the verdict, no blood, the open door at the blind wall, and that a silent head passes 10 gates.

## Limits

- 46 right picks from 15 people and 12 releases from two folds are few. The gap in Y2 is 9.1 points with a 95% interval of 0.8 to 17.4 ¹.
- The one rule was found on these 28 people after the results were known. FIT has now been scored by ten candidates. It needs its own lock and new people.
- The person masks come from one model, on five frames per window.
- No real lamp, no real room. How much light a wall gets at a desk is still an assumption.
- One webcam, stored as MPEG-4 at 640×480. The walls of a live camera can be calmer or worse.
- The four pool levels behind each v0.14 threshold cannot be computed again without a second fit. They rest on the witnessed run, the digests and the leakage test.

## Deviations from the plan

- The locked audit refused my first output folder and wrote nothing. The second call, under `.private/`, gave the digest above.
- For Y2 the harness fixed, before the freeze, how a frozen veto "stops" a pick that v0.12 never released: how many of the 12 margins of the releases its penalty exceeds.
- The leakage runs on invented people ran twice, in the rehearsal and after the freeze, with the same result.
- I fetched the 28 original videos a second time for the swing of single tiles ¹, again one at a time and deleted at once.
- The harness prints a few medians over fewer than 30 windows. They are left out of `counts.json`.

## Reproduce

Python 3.9, NumPy 1.26.4, OpenCV 4.11, PyAV 12.3, FFmpeg 9.1, safetensors 0.5.3 for the author's code. Whatever needs the held folder can only run again after a new trial at `a2c5054`. My videos, encodes, traces and the replayed v0.12 checkpoints are deleted. All numbers are in [`counts.json`](counts.json).

```sh
python v14_audit/audit_v14.py selftest --source <clean clone at a2c5054>              # 10 tests on invented data, 6 s
PYTHONPATH=v14_audit python v14_audit/video_v14.py selftest --source <clone>          # 3 tests on a drawn video, 25 s
python v14_audit/audit_v14.py score <held folder> --repo . --mine <private folder> --source <clone>
python v14_audit/audit_v14.py v15 <held folder> --repo . --mine <private folder> --v12 <replayed checkpoints>    # after score, all redteam groups and both curves
python v14_audit/added_later.py anchor <held folder> --repo . --mine <private folder> --v12 <replayed checkpoints>
```
