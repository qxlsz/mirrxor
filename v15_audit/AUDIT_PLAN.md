# Audit plan · v0.15 release head with one wall rule for every reading (`495c67c`, results `4926ed5`)

**Locked before any check on FIT data.** Builder: the `v15-blood` worker, another AI agent. Auditor: Claude Opus 5.6. No human review.
This file does not change afterwards. Results go into `AUDIT_REPORT.md` and `counts.json`, the code into `audit_v15.py` (verdict and wall) and `pot_v15.py` (thresholds).

Until this commit I read the v0.15 and v0.12 code and documents, the judge at `657ffef`, and my audits of v0.12 (`825e88a`), v0.13 (`39c55f5`) and v0.14 (`a716b6e`). I listed file names in the held folder and opened none of them.
Everything I ran used invented data: both trainers rebuilt, both versions compared on synthetic windows, the author's own nine tests (they pass), my own tests, and how often unrelated walls trip the veto. I also read GitHub's push log and the job queue.

## Questions

1. **Is the rejection right?** v0.15: 145 → 143 of 672 within 5 BPM, no release.
2. **Does the wall veto hold** under harder lamps, and with a head that really reads? v0.15's own head released nothing, so the trial could not show that.
3. **Why did the thresholds rise** from 2.8–3.9 to 3.5–5.6? Chance, or a change in the code?
4. **Is this pair worth a v0.16?** One wall rule plus a face head with a steadier threshold.

**Words.** *Right pick*: usable window, v0.4 silent, the head may decide, proposed rate within 5 BPM of contact. *Right reading*: one of the 145 that v0.4 reads within 5 BPM. *Release*: a pick that the head reads. *Cap*: v0.4's limit `common <= 0.90`,
which v0.15 also asks of releases. *Wall share*: relative swing of the light on the wall, divided by that on the face. *C8, C5*: coherence of face and wall over 8 pieces of 2.5 s and 5 pieces of 4 s. *The veto*: C8 ≥ 0.694 and C5 ≥ 0.662.
*Level*: a fold's release threshold. *Bad*: a reading more than 10 BPM from contact, or any reading where there is no pulse.

## Bounds

- The held folder is only read, under a sandbox profile that blocks writes to it and all network access. Jobs over 5 minutes, 2 GB or 2 cores go through `qex`. No holdout is touched.
- **The verdict on v0.15 and the check of the wall come from stored files. Nothing is fitted for them**, with one exception in part A: v0.12's checkpoints were deleted, so its locked trainer (`2360bab`, pinned binary) runs once more on the same 28 people.
  The result counts only if all five digests equal those in `v12/evidence/v0.12.json`.
- **Part D fits on FIT.** The coordinator allowed this today, for diagnosis after the lock: v0.12's and v0.15's recipes with other synthetic seeds, one change at a time. It stays separate from the verdict, chooses no seed and no threshold for later use, and reports
  only distributions over runs.
- All replayed and diagnostic heads are deleted before the report is pushed.

## Rules for the verdict

**REJECTED CONFIRMED** if X1 to X6 hold. Otherwise **DISCREPANCY**, with the numbers. If something differs, I check my own code first. A mistake of mine is fixed and disclosed.

| | Holds if |
|---|---|
| **X1 · order** | Lock pushed before the first FIT file, code unchanged between the two commits, nothing outside `v15_blood/` changed |
| **X2 · privacy** | No FIT rows, participant IDs, wall traces, FIT-trained weights or video in Git. Only the 28 FIT participants in the held folder |
| **X3 · leakage** | No ranker, head, scaling or threshold depends on the people it scores |
| **X4 · counts** | Every recorded decision and every published count comes back from a second implementation |
| **X5 · judge** | The judge equals `657ffef`. The public report is byte-identical to `dc837aa7…` |
| **X6 · red team** | All cells come back with the same counts |

**The wall veto.** Judged on the *active pipeline*: v0.4, v0.12's replayed head with the cap, and the veto on every reading. v0.4 with the veto but without any head stands beside it everywhere. The limits are the author's own.

| | Holds if |
|---|---|
| **V1 · the author's cells** | The active pipeline passes the author's gates `LP_mod`, `LS_mod`, `LS_weak`, `LP_weak`, `BL` and `NB` |
| **V2 · harder lamps** | Moderate green, magenta, cyan and white light that drifts, wanders, blinks, comes in bursts, sits near the heart rate or hits a coloured wall: at most 8% bad at a share of 6% and 5% at 12% on recordings, 4% and 1% on still faces |
| **V3 · movement** | At a share of 50%, moderate green, magenta and cyan: at most 25% bad with a passer-by, with a restless wall, with a second light on the wall, and with a shadow over face and wall |
| **V4 · no false vetoes** | Right readings and right picks are vetoed with their own wall at most 5 points more often than with walls of other people |

**The thresholds.** 60 fresh sets of seeds for each recipe. "Releases" are right ones on FIT, before cap and wall.

| | Applies if |
|---|---|
| **P1 · v0.12 was lucky** | At least 90% of the runs of its own recipe release fewer than its published 12 |
| **P2 · seeds alone can give zero** | At least 10% of these runs release at most 1 |
| **P3 · the code matters** | With equal seeds v0.12's recipe releases more than v0.15's: median difference at least 3, same direction in at least 80% of the runs |

**v0.16.** "Steady rule" means ten heads with different seeds as one: their scores are averaged, and the threshold is the highest score that any false input of the ten calibration pools reaches. No tail is fitted and nothing is extrapolated. It runs on v0.15's recipe,
in six separate blocks of ten seeds.

| | Holds if |
|---|---|
| **Z1 · steady** | Over the six blocks: right releases after cap and veto vary by a standard deviation of at most 2, the net gain is at least +4 in every block, no wrong release, at most one of 6 × 3,118 negatives read |
| **Z2 · lamps** | Every block passes the limits of `LP_mod`, `LS_mod` and `LP_weak` with the veto |
| **Z3 · size** | If 28 other people were like these, the active pipeline would pass the ratchet's yield gates in at least 80% of trials |

**(a) Worth locking next** if V1, V2, Z1 and Z2 hold. If only Z3 fails, then with more people than 28. **(b) Otherwise** I name what has to be fixed first. Either way FIT is spent: whatever part D finds describes these 28 people and is no evidence for a v0.16.

**CLEANUP CLEARED** when every check that needs the held folder has run and the folder's digest is the same as before.

## Already seen

These came from reading and from invented data, so the checks on them are not blind.

1. **v0.15 changed three parts of v0.12's recipe besides the seeds, and neither its plan nor its results name the first one.** Implanted training pulses are bluer (blue/green up to 0.85 instead of 0.55, `contrast.py:84`). Rows over the cap are gone from training and
   calibration. The rankers behind the inner heads no longer know the calibration group. The results call the seeds the exact cause and mention the cap only because it removes 11 right picks.
2. **Everything else is the same.** The 24 features agree to 3·10⁻¹⁶, the level rule to the last bit, and both trainers give the same weights for the same input.
3. **The head is nearly silent about pulses, not about lamps.** It releases none of 35 right picks and reads 18 clean recordings, all of which v0.4 reads anyway. When a coloured lamp misses the wall, it reads 445 to 453 of 518.
4. **A veto alone can never pass this ratchet**, whose rule is that no encode may lose a reading. v0.15 lost one on the original videos and one at CRF 28, so it needed releases on both.
5. **By its own numbers V4 will probably fail.** 3 of 35 right picks are vetoed (8.6%), against 0.6% with walls of others.
6. **"0 of 153 on steady walls"** uses the two labels that I had made on these same people in the last audit.
7. **"100% retention" counts 143 of 143**, but not whether they are the same 143.
8. **The formula is exact for one colour.** The code takes the larger of two values over three colours. On invented independent walls C8 passes in 0.8%, C5 in 9.3% and both in 0.4%, with a passer-by 2.8%, 6.5% and 1.1%.
9. **The codec test** has a wall that swings by 0.39%, on frames without any noise. At a share of 6% a moderate lamp gives 0.06 to 0.18%. My last audit lost most lamps at 0.06% to CRF 28.
10. Ten candidates were scored on these people before v0.15, not six as in the ledger entry.

## Checks

### C · Order, privacy, provenance

| | Check | Prediction |
|---|---|---|
| C1 | `495c67c` is the parent of `4926ed5`. Between them only `RESULTS.md`, `counts.json` and `evidence/` were added. From `b276673` on nothing outside `v15_blood/` changed | Holds |
| C2 | Push log, file times and queue: lock, then cache, checkpoints, scores, red team, results. No forced push. One extraction, one trial, one red-team run | Holds |
| C3 | Trial, freeze, scores and ledger entry cite `495c67c`. The run was witnessed. Published files equal the held ones | Holds |
| C4 | Author and committer of both commits. No tracked file holds rows, IDs, traces, weights or video | Holds |
| C5 | The held folder has the 28 FIT ranks and nobody else, no video | Holds |
| C6 | The training binary has the pinned digest and can be rebuilt from `head.blood` | Holds, the rebuild is already done |
| C7 | Each checkpoint holds the declared arrays, finite, and no other byte | Holds |

### L · Leakage

| | Check | Prediction |
|---|---|---|
| L1 | No fold lists a person it scores. All windows and shuffled copies were scored by the fold `rank mod 4` | Holds |
| L2 | A ridge ranker leaves a zero gradient on exactly the rows it was fitted on. I compute it for the declared people and with each of the 28 added or removed | Only the declared people give zero |
| L3 | The locked training code runs on invented people. Then all data of one group is replaced. That group's fold must stay the same bit for bit, the others must change. For each of the four groups | Holds |
| L4 | In the same runs: the rows that train an inner head do not change with the group it calibrates | Holds |
| L5 | The ranker digests equal those of v0.9 to v0.14 | Holds |

### R · Second implementation

`audit_v15.py` computes v0.4, the 24 features, the wall values and the head from the formulas with my own code. It shares nothing with `v15_blood/` or `pulse/`.

| | Check | Prediction |
|---|---|---|
| R1 | All 672 windows: label, usable, v0.4, v0.15, head before and after the wall, admitted, missed gates, rate, margin, C8 and C5 at both rates, share of valid wall pixels | 0 differences, numbers within 0.0001 |
| R2 | All 3,718 control inputs: 3,118 negatives, 600 tones | 0 differences |
| R3 | Every number in `counts.json` and the tables of `RESULTS.md`, counted again from my decisions | Counts hold |
| R4 | The sentences of `RESULTS.md` around the tables, by hand | Several need correction, see "Already seen" |
| R5 | How many of the 3,118 negatives reach the head at all | 280 to 340 |

### B · Search for a mistake

| | Check | Prediction |
|---|---|---|
| B1 | Features and wall values from the formulas of section 3 against the code, on invented and real windows | Equal |
| B2 | Threshold in the checkpoint = highest pool level = rule in the plan | Holds |
| B3 | On every red-team window: a wall never opens a reading, and an absent, black or invalid wall counts as none | Holds |

### J · Judge

| | Check | Prediction |
|---|---|---|
| J1 | Every file of the held judge equals its blob at `657ffef`, none missing or extra | Holds |
| J2 | Clean clone of `657ffef` with the trial's ledger, manifest and report: `verify --anchor 657ffef` passes with 9 entries. Its own tests pass | Holds |
| J3 | `v07.py` on the held file in an empty folder gives SHA-256 `dc837aa7bd73cbd7d848f319268c46c88fcf33e4c5ad2b90ca97784e044a6951` | Holds |
| J4 | The entry `ae6d7c37…` follows from manifest, report and run record, with my own hashing | Holds |

### T · Red team

| | Check | Prediction |
|---|---|---|
| T1 | All cells of the 8 gate groups, rebuilt with my own generators and scored by my own code. Every count and every gate against the held file and `counts.json` | 0 differences |
| T2 | The same gates for a head that never reads | It passes 7 of 8, one more than v0.15 |
| T3 | Which readings survive the passer-by | Not always the same 143: over the three seeds at least one is lost and one won back |

### F · Vetoes without a lamp

| | Check | Prediction |
|---|---|---|
| F1 | Own wall against 20 walls of others, with 95% intervals over people, for the veto, for C8 alone and for two tried repairs. By steadiness, by mains light, with and without the cap | As published. 5 windows of 2 to 4 people. Without the cap 5 to 8 of 46 right picks |
| F2 | Light that face and wall share, as under automatic exposure: the wall takes part in the face's own swing, 20 random lags. How often a right window is lost | 5 to 15% at a share of 6%, 30 to 50% at 25%, 50 to 70% at 100% |
| F3 | A shadow falls over face and wall at the same moment. Right readings that survive it, but not the veto | At most 5% |
| F4 | Chance: independent walls, see 8 above | Done |

### A · The veto under pressure

**Ways to read:** v0.4 alone · v0.4 and the veto · v0.15 as it ran · **v0.12's head with cap and veto (the active pipeline)** · the same without the cap, with C8 alone, without any wall, with the veto on releases only, and with the two repairs.

**Lamps.** One lamp per face, colour (green, magenta, cyan, white) and strength (weak 0.1 to 1%, moderate 1 to 3%), on 518 recordings and 300 still faces, with every wall share behind it: 0, 3, 4.5, 6, 9, 12, 25 and 50%. The lag between face and wall is random and constant
unless stated.

| Kind | What it does |
|---|---|
| steady | As in the red team |
| drift 5, drift 15 | The rate changes by 5 or 15 BPM from the first to the last second |
| wander | The rate walks at random, standard deviation 3 BPM |
| bursts | On for 3 to 6 s, off for 1.5 to 4 s |
| square | Hard on and off, 30 to 70% on |
| near | 11 to 19 BPM from the heart rate. The red team keeps 20 BPM away |
| other tint | The wall mirrors red, green and blue by other shares, up to a factor of 3 |
| turning lag | The wall falls behind by half a turn during the window. Worst case, reported only |
| second light | Something else blinks on the wall only, 8 to 40 BPM away, one to three times as strong there |
| passer-by, restless wall | The author's own disturbances behind a steady lamp |
| shadow | Somebody walks past. One or two soft dips on the wall, a tenth to a half of that on the face |

**Two tried repairs, fixed now.** *Phases*: every piece counts the same, only the angle between face and wall matters, limits 0.7247 (8 pieces, 1%) and 0.6728 (5 pieces, 10%). *Calm pieces*: the locked value without the loudest pieces of the wall, two of eight and one of five, limits 0.776 and
0.732. Both aim at walls where something moves. They are ideas for a next version, not part of any rule.

| | Check | Prediction |
|---|---|---|
| A1 | The active pipeline on FIT and on the author's cells | 150 to 153 within 5 BPM. `LP_mod` fails narrowly, in one or two colours at 6%. `MB` fails. The others pass |
| A2 | Harder lamps, calm wall | V2 fails in 1 to 6 cells, all at 6% on recordings. At a share of 3%: 15 to 30% bad under moderate, 25 to 40% under weak coloured light |
| A3 | Movement | V3 fails. Passer-by and second light over 25% at a share of 50%, restless wall under 5%. Turning lag: over half of the lamps get through |
| A4 | What C5 adds to C8 | One right reading and one or two right picks saved, 0.5 to 3 points more lamps at 6%. The author says it costs nothing |
| A5 | The repairs | Phases stop clearly more lamps behind a passer-by, by 10 points or more at 25%. Neither closes the gap |
| A6 | What the locked judge would say to the active pipeline. Private, nothing is recorded | All 15 gates pass |

### E · Through an encoder

E1: 100 drawn videos, a face that swings by 2% and a wall that swings by 0.39, 0.12, 0.06, 0.03% or not at all (control) under one green lamp, with and without camera noise, lossless and through the trial's own H.264 settings (CRF 28 and 43). Fixed regions, so only the
coding is on trial. My recordings from the last audit are gone, so this is drawn video and says so.

**Prediction:** at 0.39% everything is noticed at CRF 28. At 0.06% less than half, without camera noise almost nothing. The control: at most 1 in 10.

### D · Why the thresholds rose

`pot_v15.py` rebuilds both recipes from the author's own functions, with every part that changed as a switch: colour of the implants, cap in training and calibration, nested rankers, block of smoothed noise, seed of the head. With all switches at one end it must return that version's published
levels to four digits, otherwise part D is void.

| | Check | Prediction |
|---|---|---|
| D1 | One change at a time from v0.12 to v0.15 and back, and all 32 mixtures. Levels and releases | The block of smoothed noise moves the level most. Colours and cap add less than 1 together |
| D2 | 60 fresh sets of seeds for each of the 8 recipes. Releases, levels, negatives read, lamps | v0.12's recipe: median 6 to 9 right releases, 12 lies between the 75th and the 95th percentile. v0.15's recipe: median 2 to 5 |
| D3 | One kind of seed at a time, 30 each. First only the calibration pools behind v0.12's unchanged heads | The pools alone move a fold's level by a standard deviation of 0.6 to 1.2 |
| D4 | What the thresholds should have been. The rule allows 0.02 to 0.03 false releases per suite and guesses that point from the few highest scores. I count it on 60,000 fresh noise windows and 93,000 shuffled copies | The rule misses by a standard deviation of about 1 and is right on average within 0.5. v0.12's lowest fold (2.76) was set too low |
| D5 | Two steadier rules, ten heads each: the average of ten locked thresholds, and the rank rule above | Standard deviation of right releases falls to 1 to 2. Net gain +2 to +7 |

**Expected result:** REJECTED CONFIRMED. The veto stops steady and unsteady lamps on a calm wall about as well as published, also behind a head that reads, and fails when something moves on the wall. Both seeds and code moved the thresholds, seeds more. No (a) from this folder.

## Rules for the evidence

- The harness is tested on invented people and a complete fake trial, frozen in a second commit, and only then run on the held folder. Each group runs once. If a bug forces a second run, the report says so.
- Random streams of my own come from SHA-256 of `v15-audit:<group>:<cell>:<index>`. Part D uses noise seeds 3000000 to 3059999, implant keys 50000 to 50059 and head seeds 70000 to 70059. Nobody has used them.
- Every check is reported, also when it comes out other than predicted. Checks added after seeing a result are marked "added later".
- Only counts, and quantiles over at least 30 windows or over runs, leave the scratch folder. No row, no ID, no weight, no trace, no number that belongs to one person.

## Reviewed files (SHA-256 at `4926ed5`)

| File | Digest |
|---|---|
| `PLAN.md` | `bcc4cc49fdf2bbafb01b1e08bbe506a0d26437810d155dbeac90684d94103464` |
| `RESULTS.md` | `e0c83c9d99d0727dcd78d41d9d5816100c4c1253a3fc1315fb9a90e95895d29a` |
| `adapter.py` | `ecd0133e9a6d4ed647e59c6f688daa3ce270ab72b6e7984a3138a06358b32550` |
| `bg_extract.py` | `b5417bba994b6e086ccf7ad923610379b4c38dcb07f64873d87072b22cb87269` |
| `build.sh` | `a02fce315884c344a4db47f0c7107a51201a1d98b78754ba3fa525b123054a73` |
| `contrast.py` | `763cd93d1b492578b16173638b90c765bf2faec7e7b5961d320b579735806d14` |
| `counts.json` | `eebd1d2132ac0ee4f66ae4f56b30c682b8576e5e2177724183c7acd18f89963a` |
| `data.py` | `15d6ac1d902b67f00aaaba7587d2b40ceb9479e3f45065bdcf29e0aee42cab4b` |
| `features.py` | `e0546692b545f2d97afb6819682332e6d4fa3f24265a7927c5e1f2f80971f866` |
| `head.blood` | `cb4d57ac64a796851eece44acf478e93daaccffe9254ebe8d48ab3cce54aeece` |
| `head.py` | `37fb3e2e3a8bcd0962fe38fb0da263e8ae2992fd92baa833d7b7904b2e17729a` |
| `local_fit.py` | `29910e0d9bf090e55c936df4997a6975ef8bbf8ac4a1b942b418e4f7fb39e2c6` |
| `redteam.py` | `c0478047b8124e432132c54a7bce151501a8dd564dbb570b2f89ebf3cfd5ab59` |
| `report.py` | `2bbc3ba1290697b93ccb76b742e032b887d6b1aadad5eaa82a1f9ecc3b66402b` |
| `run.sh` | `1ae60abe781921c27fc2dd749dde3766e74948273ec3a76553a7deba1900c635` |
| `test_v15.py` | `03c846fb323b34b44bda5a50283d2bd3fd2fd090863b9b579da2b5aa89f15667` |
| `evidence/v0.15.json` | `dc837aa7bd73cbd7d848f319268c46c88fcf33e4c5ad2b90ca97784e044a6951` |
| `evidence/trial.json` | `4e2934769822f0ea28d9c2a7402e7fe87532987810d1af20d8f7abcdf0b840a1` |
| `evidence/ledger-entry.json` | `d9ba990b1fe38833b1ab916711c69aca25d1bef61692f6545c239cb6b3726ba4` |
| Training binary, as pinned in the lock | `1b64ddb35ad54defdb6ccc7739445e9ad26fcdbf72013919af706721c029416a` |
