# Audit report · v0.15 release head with one wall rule for every reading (`495c67c`, results `4926ed5`)

**Verdict: REJECTED CONFIRMED. CLEANUP CLEARED.**

Every published number comes back, nothing leaks, and the judge's report is byte-identical to `dc837aa7…`. v0.15 reads 143 of 672 within 5 BPM, v0.4 reads 145. **v0.4 stays the baseline.**

**The wall veto works on a calm wall, also behind a head that reads.** Under moderate green, magenta or cyan light v0.4 is wrong in 81% of recordings. With the veto it is 5%, and 6% with v0.12's head on top, if the wall gets 6% of the light's swing. Lamps that drift, wander or blink change little.
It breaks when something else moves on the wall: 82% wrong at 6% with a passer-by, 40% with a second light.

**The zero was bad luck, and v0.12's +12 was good luck.** With 60 fresh sets of seeds v0.12's own recipe releases 0 to 15 right readings, in the middle 7. v0.15's recipe does the same. The three changes in the code make no difference on average. The threshold rule makes the lottery,
because it hangs on the single highest noise score.

**v0.16: (b), not yet.** The pair is the right idea, but both halves need a repair first, the ratchet's rule turns a small gain into a coin toss, and these 28 people cannot test it any more. Both repairs are [described and tried below](#v016).

The held folder `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mirrxor-v15-7hJJvlX1` is no longer needed. I only read it: 404 files, same names, sizes, times and contents before and after.

Plan (`eeefc19`) and harness (`c562906`) were pushed before any file in the held folder was opened. Builder: the `v15-blood` worker, another AI agent. Auditor: Claude Opus 5.6. No human review. Development evidence on 28 people, not a clinical claim.
¹ marks checks added after the locked results were known ([`added_later.py`](added_later.py)). ² marks results that rest on a rebuilt v0.12 head, see [below](#the-v012-head). Neither decides anything in part 1.

---

# Part 1 · The locked verdict

| Rule of the [plan](AUDIT_PLAN.md) | Result |
|---|---|
| **X1** Order: lock first, code unchanged | holds |
| **X2** Privacy, only the 28 FIT participants | holds |
| **X3** No leakage | holds |
| **X4** Every decision and published count | holds, 0 differences |
| **X5** Judge `657ffef`, report byte-identical | holds |
| **X6** Red team | holds, 0 differences |

## Counts

A second implementation, written from the formulas and sharing no code with `v15_blood/` or `pulse/`, scored everything again. No fit was involved.

| Accepted / within 5 / over 10 BPM | v0.4 | v0.15 | v0.15's head alone | Lost to the veto | Released |
|---|---:|---:|---:|---:|---:|
| Original | 101 / 95 / 1 | 100 / 94 / 1 | 18 / 18 / 0 | 1 | 0 |
| CRF 28 | 53 / 49 / 3 | 52 / 48 / 3 | 0 / 0 / 0 | 1 | 0 |
| CRF 43 | 4 / 1 / 2 | 4 / 1 / 2 | 0 / 0 / 0 | 0 | 0 |
| **All 672, 23 people each** | **158 / 145 / 6** | **156 / 143 / 6** | **18 / 18 / 0** | **2** | **0** |

| Checked | Inputs or values | Differences |
|---|---:|---:|
| Scheduled FIT windows: label, usable, v0.4, v0.15, head before and after the wall, admitted, missed gates, rate, margin, C8 and C5 at both rates, valid wall pixels | 672 | **0** |
| Locked controls, seeds 0–99 | 1,300 | **0** |
| Fresh controls, seeds 1510000–1510099 | 1,600 | **0** |
| `smix` on the seeds of v0.11 | 300 | **0** |
| Shuffled copies of the FIT windows | 518 | **0** |
| Red team, rebuilt with my own generators | 61,868 | **0** |
| Values in `counts.json`: 723 counts and gates, 85 fold records, 1,272 red-team values | 2,080 | **0** |
| Rows in the tables of `RESULTS.md`, and numbers in its section 4 | 20 and 43 | **0** |

Head scores agree to 0.00001. The head reads 0 of 3,118 negatives and 600 of 600 tones. The 0 of 3,118 rests on 331 decisions, the admission rule stops the others.

- **"0 of 153 on steady walls" and "100% retention" are right.** The five vetoes without a lamp fall on 4 people and only on restless walls. With a passer-by exactly the same 143 readings survive, in all three seeds.
- **A head that never reads passes 7 of the author's 8 red-team gates**, one more than v0.15. Only `NS_non_silent` notices silence.
- **v0.15's head is silent about pulses, not about lamps.** It reads none of the 35 right picks. A *right pick* is a usable window where v0.4 is silent, the head may decide, and the proposed rate is within 5 BPM of contact. Of the coloured lamps that miss the wall it reads 450 to 456 of 518, each at
  the lamp's rate.

## Order, privacy, leakage and judge

- **Order.** GitHub's push log has the lock at 16:17:02 UTC and the results at 16:33:42, no forced push. First FIT file 0.3 minutes after the lock, first checkpoint 7.9, scores 8.7, red team 14.9. One extraction, one trial and one red-team run in the queue, each started once. Only `RESULTS.md`,
  `counts.json` and `evidence/` came after the lock, nothing outside `v15_blood/` changed.
- **Privacy.** 19 tracked files, none with rows, participant IDs, wall traces, FIT-trained weights or video. The held folder has the 28 FIT ranks and nobody else. Author and committer are `qxlsz <qxlsz@users.noreply.github.com>` on both commits.
- **Trainer.** `head.blood` rebuilds to the pinned binary byte for byte (`1b64ddb3…`). Each checkpoint holds its nine arrays and no other byte.
- **Rankers.** A ridge ranker leaves a zero gradient on exactly its training rows. For all five it is 7,239 to 24,210 times smaller on the declared people than with any one person added or removed. Same digests as in v0.9 to v0.14.
- **Heads and thresholds, on invented people.** I replaced all data of one group. The fold that holds it out stayed the same bit for bit, the other four models changed, for each of the four groups. Rows that train an inner head do not depend on the group it calibrates.
- **Judge.** All 169 files equal `657ffef`. `verify --anchor 657ffef` passes with 9 entries. 42 ratchet and 107 audit tests pass. The locked audit in an empty folder gives `dc837aa7bd73cbd7d848f319268c46c88fcf33e4c5ad2b90ca97784e044a6951`. The entry `ae6d7c37…` follows from its parts: 11 of 15 gates,
  failed `audit_checks`, `overall_yield_gain`, `encode_yield`, `encode_coverage`.

---

# Part 2 · Diagnosis after the lock

Nothing here changes part 1. The fits on FIT behind it were allowed for diagnosis only. No seed and no threshold from here is meant for use.

| Rule of the plan | Result |
|---|---|
| **V1** The active pipeline passes the author's six gates for lamps, blind walls and noise | holds ² |
| **V2** Harder lamps on a calm wall stay within the author's limits | **fails** ², 6 of 104 cells, all at a share of 6%, worst 10.6% (limit 8%). Without a head: 1 cell, 8.3% |
| **V3** Movement: at most 25% bad at a share of 50% | **fails** ² for the second light, 32 to 39%. Passer-by, restless wall and shadow pass |
| **V4** Vetoes on clean windows at most 5 points above walls of others | **fails** for right picks, 8.0 points (95% interval 0 to 18). Right readings of v0.4: 0.9 |
| **P1** v0.12 was lucky (90% of its runs release fewer) | not quite, 52 of 60 (87%) |
| **P2** Seeds alone can give zero | applies, 12 of 60 runs release at most one |
| **P3** The code matters | does not apply. Median difference −0.5 |
| **Z1** Ten heads as one are steady and gain at least 4 | **fails**. Steady (standard deviation 1.4), but the net gain is +1 to +5 |
| **Z2** Their lamps stay within the limits | holds in all 6 blocks |
| **Z3** 28 people like these would be enough | holds ² with 80.5% (limit 80%), but only for v0.12's own lucky draw |

## The v0.12 head

The plan asked for v0.12's exact checkpoints. The one replay gave the published fold records to the last digit but only 2 of 5 file digests, and was deleted as the rule demands. The cause: NumPy's sums are not repeatable to the last bit. On invented people three runs of the locked trainer differ
only in the `scale` array, by 3 to 6·10⁻¹⁷, and agree bit for bit in weights and thresholds.

The coordinator allowed no second replay, but the head that part D rebuilds from v0.12's recipe and seeds. It is **not digest-exact**. It reproduces all five rankers, all thresholds and pool levels to four digits, the 170 / 157 / 6 readings by encode, 24 people, the 12 releases, and the published counts on the locked
controls, the `smix` seeds and the shuffled copies.

## The wall veto

| Way of reading ² | FIT | Releases | v0.4 readings lost | Author's gates | Ratchet, private |
|---|---:|---:|---:|---:|---:|
| v0.4 | 158 / 145 / 6 | | | 2 of 8 | |
| v0.4 with the veto | 156 / 143 / 6 | | 2 | 7 of 8 | 11 of 15 |
| v0.15 as it ran | 156 / 143 / 6 | 0 | 2 | 6 of 8 | 11 of 15 |
| **Active: v0.12's head, cap, veto** | **164 / 151 / 6** | **8, all right** | **2** | **6 of 8** | **15 of 15** |
| Active with C8 alone | 163 / 150 / 6 | 8 | 3 | 6 of 8 | 15 of 15 |
| Active without a wall | 168 / 155 / 6 | 10 | 0 | 2 of 8 | 15 of 15 |

*Cap*: v0.4's limit `common <= 0.90`, also for releases. The active pipeline misses `MB` by the same two windows as v0.15 (25.29%, limit 25%), and `NS`, because its head reads 234 of 300 synthetic pulses instead of 240.

**C5 costs little and saves little.** It keeps one right reading and no right pick. In return 6.0 instead of 5.5% of moderate and 24.3 instead of 23.5% of weak lamps get through at a share of 6%.

### Harder lamps

Recordings with a bad reading in percent, moderate green, magenta and cyan light, 1,554 windows per row. First v0.4 with the veto, then the active pipeline ².

| Lamp | Misses the wall | 3% | 6% | 12% | 25% | 50% |
|---|---:|---:|---:|---:|---:|---:|
| steady | 81 / 90 | 11 / 14 | 5 / 6 | 2 / 3 | 1 / 2 | 1 / 1 |
| rate drifts by 15 BPM | 81 / 89 | 12 / 15 | 5 / 6 | 2 / 3 | 1 / 2 | 1 / 1 |
| rate wanders | 80 / 89 | 13 / 15 | 4 / 6 | 2 / 3 | 1 / 2 | 1 / 2 |
| comes in bursts | 62 / 68 | 16 / 18 | 6 / 7 | 2 / 3 | 2 / 2 | 1 / 2 |
| blinks hard | 59 / 64 | 8 / 11 | 3 / 4 | 1 / 2 | 1 / 1 | 0 / 1 |
| 11 to 19 BPM from the heart rate | 81 / 89 | 21 / 24 | 7 / 9 | 3 / 4 | 1 / 3 | 1 / 2 |
| coloured wall | 81 / 90 | 15 / 18 | 6 / 8 | 3 / 3 | 1 / 2 | 1 / 2 |
| shadow over face and wall | 76 / 81 | 11 / 14 | 4 / 5 | 2 / 3 | 1 / 2 | 1 / 1 |
| **restless wall**: ripple, drift, step | 81 / 90 | 55 / 61 | 28 / 32 | 10 / 12 | 3 / 4 | 1 / 2 |
| **passer-by** | 81 / 90 | 80 / 89 | 74 / 82 | 54 / 61 | 28 / 32 | 10 / 12 |
| **second light on the wall** | 81 / 90 | 42 / 47 | 36 / 40 | 33 / 37 | 32 / 36 | 32 / 36 |
| *lag that turns by half a circle, worst case* | 81 / 90 | 78 / 87 | 78 / 87 | 79 / 87 | 79 / 87 | 80 / 88 |

- **Weak light** (0.1 to 1% on the face) stays hard: 35% bad at a share of 3%, 24% at 6%, 16% at 12%, 11% at 50%. v0.4 alone has 43%. White light is harmless in every kind.
- **Still faces** are closed by the cap. Moderate lamps leave 0.8% at 6% and none from 12% up, weak ones 30% and 18%.
- **Why the author's `MB` gate fails** ¹. At a share of 50% the veto leaves 2% of v0.4's bad readings if nothing else blinks on the wall, 57% if a second rhythm is 10 to 48 BPM away from the lamp, and 69% within 10 BPM. A piece of 2.5 s listens 48 BPM to either side.
- **Clean windows.** The veto takes 2 of 145 right readings (1 person) and 3 of 35 right picks (3 people). Without the cap it would be 8 of 46. If the wall takes part in the face's own swing, as under automatic exposure, 8% of right windows are lost at a share of 6%, 38% at 25% and 55% at 100%.
- **Through an encoder**, on drawn videos: the veto notices 20 of 20 lamps at CRF 28 when the wall swings by 0.39%, as in the author's test, 13 of 20 at 0.12% and none of 20 at 0.06%. At a share of 6% a moderate lamp gives 0.06 to 0.18%. At CRF 43 without camera noise the encoder alone sets off 4 of 10 vetoes.

### A better ear ¹

| | Cost on FIT: right readings, right picks | Steady lamp, 6% | Restless wall, 6% | Passer-by, 25% | Second light, 6% | Bursts, 6% |
|---|---:|---:|---:|---:|---:|---:|
| Locked veto (C8 and C5) | 2, 3 | 6 | 32 | 32 | 40 | 7 |
| Angle only: every piece counts the same | 0, 0 | 4 | 13 | 26 | 44 | **38** |
| **Narrow: eight Slepian tapers over 20 s** | 2, 3 | **4** | 28 | **11** | **17** | **4** |

Active pipeline, percent bad ². The **narrow** rule is the textbook coherence with eight orthogonal tapers over the whole window (Thomson 1982, time-bandwidth 4.5). It listens 13.5 instead of 48 BPM to either side, has no pieces and so no alias at 24 BPM, and needs no C5. Chance follows the same formula, so the limit stays
0.694. Unrelated walls reach it in 0.0 to 1.2%. The failing `MB` gate would pass (18.5%). `LS_mod` would miss by one window of 300. Nothing helps at a share of 6% with a passer-by: 74% stay wrong.

"Angle only" was one of two repairs fixed in the plan. It never vetoes a clean right window, but misses lamps that burn in bursts. The other one, leaving out the wall's loudest pieces, is worse than the locked veto where something moves.

## Why the thresholds rose

**On the published runs: one noise window in fold 0, nested rankers in fold 1.** All 12 releases of v0.12 come from these two folds, which hold 38 of the 46 right picks. My rebuild returns the published thresholds of both versions to four digits.

| One change at a time ¹ | Thresholds, folds 0 to 3 | Right releases, folds 0 to 3 |
|---|---|---|
| **v0.12** | 2.76 · 3.82 · 3.87 · 3.60 | 7 · 5 · 0 · 0 |
| with v0.15's head seed | 2.90 · 3.34 · 3.40 · 3.77 | 5 · 6 · 0 · 0 |
| with v0.15's bluer implants | 2.86 · 3.12 · 4.16 · 3.46 | 5 · 6 · 0 · 0 |
| with the cap in training and calibration | 2.88 · 4.20 · 4.53 · 4.12 | 5 · 2 · 0 · 0 |
| with nested inner rankers | 2.68 · **5.01** · 2.84 · 3.13 | 7 · **0** · 0 · 0 |
| with v0.15's block of smoothed noise | **5.38** · 4.76 · 4.03 · 3.40 | **0** · 1 · 0 · 0 |
| **v0.15** | 5.12 · 5.61 · 4.30 · 3.51 | 0 · 0 · 0 · 0 |
| with v0.12's block of smoothed noise | 2.90 · 5.48 · 4.36 · 3.50 | 6 · 0 · 0 · 0 |
| with that and v0.12's inner rankers | 2.97 · 3.47 · 4.55 · 3.83 | 3 · 5 · 0 · 0 |

- **Fold 0 hangs on a single window.** In the new block one window of smoothed noise scores 2.70, the next one 0.94. With it the rule asks for 5.38, without it for 2.39.
- **The rule doubles the highest score.** For smoothed noise the threshold is, on a softplus scale, 1.97 times the highest score minus 0.97 times the 19th. From about 225 scores it guesses the point that one input in 6,700 would pass.

**On average: nothing but chance.** 60 fresh sets of seeds for each of the eight recipes between v0.12 and v0.15, 480 runs:

| | v0.12's recipe | v0.15's recipe | All eight recipes |
|---|---:|---:|---:|
| Right releases, median (range) | 7 (0 to 15) | 7 (0 to 15) | 7 in each |
| Standard deviation | 4.1 | 4.0 | 3.8 to 4.4 |
| Runs that reach v0.15's own gate of +4 with cap and veto | 15 of 60 | 19 of 60 | 15 to 21 of 60 |
| Wrong releases, negatives read by the head | 0, 0 | 0, 0 | 0, 0 |
| Runs within the author's lamp limits (`LP_mod`, `LS_mod`, `LP_weak`) | 60 of 60 | 60 of 60 | 60 of 60 |

The published 12 has 52 of 60 runs below it. The published 0 comes up once in 60. **So the heads are sound and the thresholds are not.**

**The rule is also too high.** I counted on 60,000 fresh noise windows and 93,000 shuffled copies where the thresholds should lie for the author's own budgets. The rule lands 1.1 (v0.12's recipe) and 0.9 (v0.15's) above that, with a standard deviation of 1.0. The counted point itself moves by 0.27. At counted thresholds
the stored heads of both versions release the same number: 8 right picks each.

**The model meant for new people is almost silent** ¹. `full`, fitted on all 28, has a threshold of 4.76 in v0.12 and 5.02 in v0.15. Of 36 right picks under the cap it releases 1 and 2, on the very people it was trained on. "Frozen verified weights", as the results suggest, would test next to nothing.

## v0.16

**(b). Not worth a lock as proposed.** Four things stand in the way, in this order:

| | Blocker | Repair, as far as I could try it |
|---|---|---|
| **1** | **The threshold hangs on one noise window.** Two runs in three miss +4 | **Count instead of guessing** ¹. Same budgets, 59,000 fresh noise windows under the final head and 60 sets of shuffled copies under the inner heads, from training people only. The threshold then moves by 0.25 instead of 1.0. v0.12's recipe gains +5.2 ± 1.1 (2 to 7) after cap and veto instead of +1.6 ± 2.8, and 56 instead of 15 of 60 runs reach +4. v0.15's recipe: +4.6 ± 1.3, 48 instead of 19. No wrong release, no negative read, all lamp limits kept in all 120 runs. `full` releases 9 of its 36 instead of 5 on average |
| **2** | **The veto listens too widely.** A second rhythm on the wall hides the lamp | The narrow rule above ¹ |
| **3** | **The ratchet lets no encode lose a reading.** At CRF 28 the veto costs one right reading and the head wins about one back | Even with counted thresholds only 63% of trials on 28 people like these would pass, and 57% with 224 ¹. More people do not help. Lock the veto as a change of its own, with a limit for what it may cost. Measured against *v0.4 with the veto*, the same heads would pass in 99% |
| **4** | **FIT is spent.** Eight recipes, one median. Eleven candidates, and two of four folds hold 38 of 46 right picks | People nobody has scored, and a real lamp in front of a real wall |

Averaging ten heads, my plan's idea for a steadier rule, is not needed. It gains +1 to +5 with the highest score of ten pools as the threshold, and 0 to +1 with ten averaged thresholds.

**What I would lock instead, on new people:**

1. **First the veto alone:** v0.4 with the narrow rule on every reading. It fails if it costs more right readings than a limit set beforehand, on any encode, or if a lamp cell breaks the author's limits. It has to be allowed without a gain, because its gain is safety and the ratchet has no lamp in it.
2. **Then the head against that:** `full`, retrained once, threshold counted, no number from this audit. It fails with any loss on an encode, any added large error, or a negative read.
3. **Cells that must be in it:** second light and passer-by at shares of 6 to 25%, a lamp near the heart rate, bursts, a lamp through pixels *and* encoder, *all* bad readings instead of added ones, and a gate that a silent head fails.
4. **Accept in writing:** a lamp that misses the wall (88 to 90% of recordings wrong with v0.15, 79 to 83% with v0.4), and a passer-by at a desk's share.
5. **A bench with one real lamp**, a second screen, somebody walking past, and the app's own beating ring. It would light face and wall in step with the measured heart, and the veto would take that for a lamp.

Another recipe on these 28 people would measure nothing: what recipes change is smaller than what seeds change.

---

## To correct in `RESULTS.md` and `PLAN.md`

| Statement | Finding |
|---|---|
| "Exact cause of `0` withheld FIT releases": the spread of the threshold rule over seeds (section 5) | Right for fold 0 and on average. In fold 1 it was the nested rankers, which the results do not name as a cause |
| Neither file says that the implanted pulses are bluer than in v0.12 | `contrast.py:84`, blue/green up to 0.85 instead of 0.55. Without effect on average |
| "Validated … across EVERY lamp, blind-wall, and clean-face retention stress test", "passed every single … check" | The author's own cells with a passer-by leave 24 to 81% bad, and their gate fails |
| C5 comes "with zero loss of lamp recall" (plan) | 0.5 to 0.8 points more lamps get through at a share of 6% |
| Chance follows an "exact" formula (plan) | For one colour. The code takes the larger of two values over three. Unrelated walls trip the veto in 0.0 to 1.1% |
| H.264 CRF 28 is verified (plan, 5B item 8) | At a wall swing of 0.39% on frames without noise. At 0.06% nothing is noticed |
| Next step: "evaluating frozen verified face weights" on new people | The model for new people releases 1 of 36 right picks |
| v0.4 is wrong in "80.1%–84.0%" | 79.9% |
| Weak lamps on still faces: "`>70%` cut at 25% and `>93%` cut at 50%" | Green: 69.3% and 92.9% |
| 6 earlier candidates in the ledger entry | 10 |

## Where I was wrong

- **`LP_mod`.** I expected the active pipeline to fail it narrowly. It passes, worst cell 7.3% (limit 8%).
- **v0.15's recipe.** I expected a median of 2 to 5 right releases against 6 to 9 for v0.12's. Both have 7.
- **The threshold rule.** I expected it to be right on average within 0.5. It is about 1 too high.
- **Passer-by at 50%.** I expected over 25%. It is 12% with a second rhythm that stays 20 BPM away from the lamp. The author's version may sit on the lamp's rate and leaves 25%.
- **The same 143.** I expected at least one reading lost and one won back.
- **The repairs.** "Angle only" gains 6 points behind a passer-by at 25%, not 10. Leaving out loud pieces makes it worse.
- **C5** saves no right pick under the cap, not one or two. **Ten heads** gain less than I thought. **The encoder** alone set off 4 of 10 vetoes at CRF 43, not at most 1.

My other predictions held, among them the verdict, 7 of 8 gates for a silent head, 6 of 104 harder cells, 15 of 15 ratchet gates, v0.12's lowest fold set too low (2.76, counted 3.56), and the block of smoothed noise as the strongest single change.

## Limits

- Everything in part 2 describes these 28 people. The counted threshold and the narrow rule were found here, after the results were known. They need their own lock and new people.
- The chances to pass a trial assume that other people are like these. That flatters them.
- The lamps were laid over the colour traces, not over video. My own encoder check uses drawn videos. No real lamp, no real room, and nobody has measured what share a wall gets at a desk.
- One webcam, stored as MPEG-4 at 640×480.
- 35 right picks from 13 people carry V4. Its interval reaches from 0 to 18 points.

## Deviations from the plan

- **The replay** failed its digest rule, see [above](#the-v012-head). V1 to V3, Z3 and everything marked ² are therefore a diagnosis and not locked rules.
- The branch first appeared on GitHub at the unchanged `4926ed5`, because a command stopped before the commit. The plan followed right after, and before any FIT file.
- I looked at the harder lamps for v0.4 and v0.15 before the active pipeline ran. The frozen harness did not change.
- The queue log for the order check held only the candidate's three jobs, since mine name the held folder too.
- In `added_later.py` the commands `veto`, `candidate` and `counted` ran more than once, each time with more output and the same earlier numbers.
- `counts.json` leaves out three ways of reading in the lamp tables that the report does not use.

All replayed and diagnostic heads, the evidence bank and my private rows are deleted.

## Reproduce

Python 3.9, NumPy 1.26.4, PyAV 12.3, FFmpeg 9.1, safetensors 0.5.3 for the author's code. Whatever needs the held folder can only run again after a new trial at `495c67c`. All numbers are in [`counts.json`](counts.json).

```sh
python v15_audit/audit_v15.py selftest --source <clean clone at 495c67c>                                  # 10 tests on invented data, 20 s
python v15_audit/pot_v15.py selftest --source <clone> --old <clean clone at 2360bab> --binary <v15>        # both recipes come back digit for digit, 7 tests
python v15_audit/audit_v15.py score <held folder> --repo . --mine <private folder> --source <clone>
python v15_audit/audit_v15.py lamps <held folder> --mine <private folder> --faces real --kind bursts
python v15_audit/added_later.py selftest                                                                   # 5 tests, among them the tapers
```
