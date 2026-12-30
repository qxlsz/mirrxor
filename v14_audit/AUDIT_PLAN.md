# Audit plan · v0.14 release head with a background patch (`a2c5054`, results `b276673`)

**Locked before any check on FIT data.** Builder: the `v14-blood` worker, another AI model. Auditor: Claude Opus 5.6. No human review.
This file does not change afterwards. Results go into `AUDIT_REPORT.md` and `counts.json`, the code into `audit_v14.py` and `video_v14.py`.

Until this commit I read the v0.14 code and documents, the frozen v0.4 code, the judge at `657ffef`, and the audits of v0.12 (`825e88a`), v0.13 (`39c55f5`) and the wall
guard D7 (`d3160d7`). I listed file names in the held folder and opened none of them. I ran three things, none of them on FIT data: I rebuilt the trainers of v0.12 and v0.14, I ran the
locked v0.12 trainer twice on invented people, and I measured how often the wall values react to an unrelated wall by chance. I also read GitHub's push log and the list of queue jobs.

## Questions

1. **Is the rejection right?** v0.14 keeps every v0.4 reading and may release more. It released none: 145 → 145 of 672 within 5 BPM.
2. **Is the background patch really background?** Or does it hold skin, neck, clothes, movement or blood?
3. **Is v0.15 worth a lock?** The author proposes v0.12's face head with its own thresholds, and the wall check as a separate veto that never touches them.

**Words.** *Right pick*: usable window, v0.4 silent, the head may decide, proposed rate within 5 BPM of contact. There are 46. *Right reading*: one of the 145 that v0.4 reads within 5 BPM.
*Wall share*: relative swing of the light on the wall, divided by that on the face. *Wall values*: the six features 24 to 29. *C8*: coherence of face and wall over eight pieces of 2.5 s, the core of these values.
*Silent wall*: all six values are 0.

**Bounds.** The held folder is only read, under a sandbox profile that blocks writes to it and all network access. Anything over 5 minutes, 2 GB or 2 cores goes through `qex`. No holdout is touched and no threshold is
tuned on FIT. The brief rules out fitting on FIT. I asked the coordinator about two points, and both were approved with limits:

- **One replay of v0.12.** Its checkpoints were deleted after its audit. I may run its locked trainer (`2360bab`, pinned binary) once more on the same 28 people, only for question 3. The result counts only if all five
  checkpoint digests equal those in `v12/evidence/v0.12.json`. Otherwise I report bounds: v0.12's 12 releases are a subset of the 46 right picks, since the five ranker digests in both public records are the same.
- **The 28 source videos.** The held files store neither pixels nor tile positions. I may fetch the 28 public FIT videos at `bf59b3cd` again. Each one is deleted as soon as its numbers are taken. No pixel and no row per person goes into Git.

## Rules for the verdict

**REJECTED CONFIRMED** if X1 to X6 hold. Otherwise **DISCREPANCY**, with the numbers. If something differs, I check my own code first. A mistake of mine is fixed and disclosed.

| | Holds if |
|---|---|
| **X1 · order** | Lock pushed before the first FIT file, code unchanged between the two commits, nothing outside `v14_blood/` changed |
| **X2 · privacy** | No FIT rows, participant IDs, background traces, FIT-trained weights or video in Git. Only the 28 FIT participants in the held folder |
| **X3 · leakage** | No ranker, head, scaling or threshold depends on the people it scores |
| **X4 · counts** | Every recorded decision and every published count comes back from a second implementation, the 518 of 518 patches included |
| **X5 · judge** | The judge equals `657ffef`. The public report is byte-identical to `33641d3c…` |
| **X6 · red team** | All cells come back with the same counts |

**The patch.** Each rule is answered on its own.

| | Applies if |
|---|---|
| **G1 · blood** | The patch holds at least 1% of the face's pulse swing and the 95% interval (resampling people) excludes 0. Or more than 3% of usable windows lock to the contact trace at the 1% limit |
| **G2 · people** | In at least 10% of usable windows more than 5% of the patch's pixels lie on a person |
| **G3 · unsteady** | In at least 10% of usable windows the patch drifts by more than 5% or steps by more than 1% within 0.2 s |
| **G4 · it matters** | A patch made only of tiles without a person changes the wall veto on 3 or more of the 46 right picks, or the rejection of lamps at a share of 0.06 to 0.12 by 5 points or more |

**v0.15 as proposed is worth a lock** if Y1 to Y3 hold. If only Y3 fails, it is worth a lock **with changes**, which I name and try. If Y1 or Y2 fails, it is not.
The rule uses the *frozen* veto of section D. The two others are reported beside it.

| | Holds if |
|---|---|
| **Y1 · yield** | At least 8 of v0.12's 12 releases survive the veto, and no wrong one is added |
| **Y2 · no false vetoes** | The veto stops right picks with their own wall at most 5 points more often than with walls of other people |
| **Y3 · lamps in a lit room** | The combination passes the author's gates `LS_room50`, `LS_room25`, `LP_room50` and `LP_room25` with the limits of section 6B |

A wall that the lamp does not reach cannot help anybody, so it is no part of this rule. Its numbers stand beside the result.

**CLEANUP CLEARED** when every check that needs the held folder has run and the folder's digest is the same as before.

## Already seen

These came from reading, so the checks on them are not blind.

1. **Most gates of the red team pass without a head.** They count added bad readings, and a silent head adds none. Only `NS_non_silent` and the synthetic half of `MB_passerby_retention` need a reading.
2. **"100% retention" on recordings tests nothing.** All 145 readings are v0.4's, and v0.4 never looks at the wall.
3. **No lamp ever went through a pixel or an encoder.** The red team lays its light over colour traces that were taken *after* encoding. A wall swing of 0.05% is 0.06 of a grey level. An encoder may erase that. D7's audit had named this as open.
4. **The tiles stand still, the pixels in them do not.** Which pixels count is decided again in every frame, by brightness and skin colour. So "zero moving-boundary coupling" holds for the rectangle only.
5. **The patch reaches below the chin.** It starts 0.6 face widths beside the face and covers every tile that touches the range down to 1.1 face heights. Shoulders are wider than that. The skin rule does not see clothes, and the test video has no body.
6. **A blind wall opens nothing and stops nothing.** The "zero D7 hole" compares v0.14 with itself without a wall. Under a green lamp that misses the wall the head alone still reads 90 of 300 still faces, with a threshold of 18.1. v0.12's was 4.8.
7. **The comparison behind the author's cause is uneven.** He holds a narrow tone of 0.05% against the *broadband* noise of the wall. What counts is the noise near the lamp's rate.
8. **The lamp level lies above every lamp in its pool by construction.** The rule adds 2.3 times the tail's slope to the highest score, because share over budget is 10.
9. **By chance** at least one wall value is below 0 in 11% of clean tones beside an unrelated synthetic wall.
10. The brief says `v12_blood/`. The folder is called `v12/`. The author himself states that nine candidates came before, not the six in the ledger entry.

## Checks

### C · Order, privacy, provenance

| | Check | Prediction |
|---|---|---|
| C1 | `a2c5054` is the parent of `b276673`. Between them only `RESULTS.md`, `counts.json` and `evidence/` were added. From `0b5ccb7` on nothing outside `v14_blood/` changed | Holds |
| C2 | Push log, file times and queue: lock, then cache, checkpoints, scores, red team, results. No forced push. One extraction, one trial, one red-team run | Holds |
| C3 | Trial, freeze, scores and ledger entry cite `a2c5054`. The run was witnessed. Published files equal the held ones | Holds |
| C4 | Author and committer of both commits. No tracked file holds rows, IDs, traces, weights or video | Holds |
| C5 | The held folder has the 28 FIT ranks and nobody else, no video | Holds |
| C6 | The training binary has the pinned digest and can be rebuilt from `head.blood` | Holds, the rebuild is already done |
| C7 | Each checkpoint holds the declared arrays, finite, and no other byte | Holds |

### L · Leakage

| | Check | Prediction |
|---|---|---|
| L1 | No fold lists a person it scores. All windows and shuffled copies were scored by the fold `rank mod 4` | Holds |
| L2 | A ridge ranker leaves a zero gradient on exactly the rows it was fitted on. I compute it for the declared people and with each of the 28 added or removed | Only the declared people give zero |
| L3 | The locked training code runs on invented people. Then all data of one group is replaced, wall included. That group's fold must stay the same bit for bit, the others must change. For each of the four groups | Holds |
| L4 | In the same runs: the rows that train an inner head do not change with the group it calibrates | Holds |
| L5 | The ranker digests equal those of v0.9 to v0.13 | Holds |

### R · Second implementation

`audit_v14.py` computes v0.4, the 30 features, the patch rule and the head from the formulas with my own code. It shares nothing with `v14_blood/` or `pulse/`.

| | Check | Prediction |
|---|---|---|
| R1 | All 672 windows: label, usable, v0.4, v0.14, head alone, admitted, missed gates, rate, margin, share of valid wall pixels | 0 differences, margins within 0.01 |
| R2 | All 3,718 control inputs: 3,118 negatives, 600 tones | 0 differences |
| R3 | Every number in `counts.json` and in the result tables of `RESULTS.md`, counted again from my decisions | Counts hold |
| R4 | The numbers in section 5 of `RESULTS.md`: scores of picks and tones, wall noise, weight sums. His 100 lamp windows have unknown seeds, so I use my own | Hold within rounding, medians of the lamps within 15% |
| R5 | How many of the 3,118 negatives reach the head at all | 300 to 380 |

### J · Judge

| | Check | Prediction |
|---|---|---|
| J1 | Every file of the held judge equals its blob at `657ffef`, none missing or extra | Holds |
| J2 | Clean clone of `657ffef` with the trial's ledger, manifest and report: `verify --anchor 657ffef` passes with 9 entries. Its own tests pass | Holds |
| J3 | `v07.py` on the held file in an empty folder gives SHA-256 `33641d3cf1a9fd1b70f5ecfc45284812798f1862c67bd2022464774901ce2b48` | Holds |
| J4 | The entry `38e1a76e…` follows from manifest, report and run record, with my own hashing | Holds |

### T · Red team

| | Check | Prediction |
|---|---|---|
| T1 | All cells of the 12 gate groups, rebuilt with my own generators and scored by my own code. Every count and every gate against the held file and `counts.json` | 0 differences |
| T2 | The same gates for a head that never reads | 10 of 12 pass |

### B · Search for a mistake

| | Check | Prediction |
|---|---|---|
| B1 | The 30 features from the formulas of section 4 against the code, on invented and real windows | Equal |
| B2 | Threshold in the checkpoint = highest pool level = rule in the plan | Holds |
| B3 | On every real window and every lamp cell: the wall never raises the score, and an absent, black or invalid wall gives the same score as none | Holds |

### W · The author's cause for the zero

He says: lamp twins whose light drowns in the wall's own noise pushed the thresholds to 11.6 to 21.2. I score his lamp twins again with the final heads, on people these heads never saw, and synthetic ones with new seeds.

| | Check | Prediction |
|---|---|---|
| W1 | Right and wrong picks above the thresholds as stored, without the lamp pool, and at v0.12's published thresholds | 0, 5 and 5 to 9 right |
| W2 | Among the 1% highest lamp twins of the room pool: how many have a silent wall | At least 70% |
| W3 | The same threshold rule without the twins whose wall swings by less than 0.1%, and without those with a silent wall | The level falls below 8 in at least 3 of 5 models. Still at most 5 right picks |
| W4 | How much of each level is extrapolation above the highest score | 3 to 6 |

### H · The patch, from the held files

| | Check | Prediction |
|---|---|---|
| H1 | Does the skin rule know these people? The rule applied to their own forehead and cheeks, per window | At least 85% of regions count as skin. For 2 to 6 people one region mostly does not |
| H2 | Blood in the patch: its swing at the contact rate as a share of the face's, in step with the face, over the 145 right readings. And the number of windows that lock to the contact trace, against contact traces of other windows | Within ±2%, interval includes 0. At most 3% of windows |
| H3 | Drift, steps, and how much the share of valid pixels moves. How much of the patch's 0.7 to 3 Hz swing follows from that share | 10 to 30% drift by more than 5%. The share moves by under 3 points in 80% of windows |
| H4 | Light that face and wall share away from the pulse, against walls of other people | Median C8 at most 0.05 higher |
| H5 | False vetoes on the 46 right picks and the right readings, with their own wall and with 20 walls of other people each | Any value below 0: 10 to 25%. C8 over its 1% limit: at most 3 of 46. Not above chance by more than 5 points |

### V · The patch, from the videos

| | Check | Prediction |
|---|---|---|
| V1 | My own extractor on all 28 videos and 3 encodes, against the held patches and faces | Equal within 10⁻⁶ grey levels |
| V2 | Share of the patch that lies on a person. Judge: Apple's on-device person segmentation, five frames per window of the original video. Control: the middle of each face box must lie on a person | Over 5% of the patch in 40 to 80% of windows |
| V3 | Skin that the rule missed: valid pixels on a person within 8 units (Cb, Cr) of that person's own cheek | At most 1% of the patch in 90% of windows |
| V4 | Where the person pixels are | At least 80% in tiles whose middle is below the chin |
| V5 | A patch without the tiles that hold more than 1% person. Its noise, false vetoes, and lamps rejected | 10 to 40% less noise. The veto changes on at most 3 right picks |
| V6 | A patch with one fixed set of pixels per window | Noise changes by under 10% |

### P · A lamp through pixels and encoder

I lay a lamp over the pixels of the 28 originals: full strength on the face, the wall share outside the patch's inner border, a ramp between. Rounding to 8 bits is unbiased. Then the trial's own encodes (CRF 28 and 43) and extraction.
Eight cells, one per window, rotated over people: swing on the face 0.5% or 2%, wall share 0.06, 0.12, 0.25 or 0.5. Once each in green, magenta, cyan and white. Beside it the same lamp laid over the traces, as in the red team.
Measured at the lamp's own rate: how much of the wall's swing survives, and how often C8 passes its 1% limit.

**Prediction:** without a new encoding both ways agree within 5 points. At CRF 28 less than 70% of the swing survives where the wall swings by 0.12% or less, and the lamp is noticed 10 to 40 points less often. At CRF 43 less than 30%, and hardly above chance.

### D · v0.12's head behind the wall veto (after the verdict, development only)

**Three vetoes, fixed here.** *Frozen*: the penalty that the stored v0.14 fold head itself gives for the wall, its score without the wall minus its score with it, taken off v0.12's margin. *Coherence*: withhold if C8 is at least
0.694, which 1% of independent walls reach by the formula for eight pieces, √(1 − 0.01^(1/7)). *Any*: withhold if any wall value is below 0. I choose no number on FIT. The weights behind the frozen penalty come from the
v0.14 trial, and each fold's never saw the people it is used on. *The combination* is v0.12's head with the frozen veto.

**Rejected** counts among windows that the head may decide and whose proposed rate is the lamp's, within 5 BPM. For the frozen veto only those that v0.12's head would read. If the replay is not exact, the frozen veto and the combination drop out of D2 to D7.

| | Check | Prediction |
|---|---|---|
| D1 | How many of the 12 releases survive each veto, by encode, and how many wrong ones appear. If the replay is not exact: bounds | Frozen 9 to 12, coherence 11 to 12, any 9 to 12 |
| D2 | The rejection curve. Green, magenta, cyan, white and pure green, weak (0.1 to 1%) and moderate (1 to 3%), wall share 0, 0.02, 0.04, 0.06, 0.09, 0.12, 0.15, 0.25, 0.5, 1. On 300 still faces and the 518 recordings with their own wall. One lamp per face, only the wall share changes. The same by swing of the wall in percent | Coherence veto on recordings, moderate green: at least 95% rejected from 0.25 up, 85 to 98% at 0.12, 60 to 90% at 0.06, 10 to 35% at 0.02. Weak: 40 to 65% at 0.25, 10 to 25% at 0.06 |
| D3 | Blind wall. The combination under a lamp that misses the wall | As bad as v0.12: at least 95% of still faces read under moderate green and magenta |
| D4 | The same lamps while somebody moves in the background, with the author's own disturbance. The red team has movement or a lamp, never both | At share 0.25, moderate, 20 to 60 points fewer rejected |
| D5 | Could this wall have shown a lamp as weak as this pulse? A copy of the face's own swing is laid over its wall, 20 random lags per share. The smallest share that is noticed 9 times in 10 | Median over the right picks 0.2 to 0.5. At 0.06 hardly any wall could |
| D6 | The author's 12 gates for the combination, on his own cells | `NS` passes. The weak cells at 0.25 and below fail |
| D7 | The same with v0.4's upper spatial limit (`common <= 0.90`) put back, which the v0.12 audit had proposed | 10 of 12 releases stay. Still faces are closed at every wall share, recordings are not |

**Expected result:** REJECTED CONFIRMED. The patch holds clothes but no blood. Decoupling brings most of the 12 back, and the wall stops strong light in a lit room. Weak light at laptop distance and light that misses the wall stay open.

## Rules for the evidence

- The harness is written and tested on invented data, frozen in a second commit, and only then run on the held folder. Each group runs once. If a bug forces a second run, the report says so.
- Random streams of my own come from SHA-256 of `v14-audit:<group>:<cell>:<index>`.
- Every check is reported, also when it comes out other than predicted. Checks added after seeing a result are marked "added later".
- Only counts and quantiles over at least 30 windows leave the scratch folder. No row, no ID, no weight, no trace, no pixel, no number that belongs to one person.
- FIT has now been scored by ten candidates. H, V, P and D describe these 28 people. They choose nothing for use.

## Reviewed files (SHA-256 at `b276673`)

| File | Digest |
|---|---|
| `PLAN.md` | `3f6edd242a833f45cd616a2012846700befa61cdadc3cc77d73e4ed0ce587303` |
| `RESULTS.md` | `115de26574c53aac17f566e643127a095a93995f48df5bb2fd203e3a03fe2756` |
| `adapter.py` | `ad31e09f5f5b141e81ef18d396df7b25a7b167ae7885e28ccd853d88723e2ba3` |
| `bg_extract.py` | `7cbaf1485e6e7ce28903b55f386d715419a33008e8ed0c50ab89525ece80389c` |
| `build.sh` | `6e2caf23f4c5ee765b4f953b33366d07a46cc1520de4e125c00388c65b0675ef` |
| `contrast.py` | `2089f33a2a3ab3d7dda180f1f7213fc6b3e57a7e6199f7cc8a464569d19853ee` |
| `counts.json` | `0320ce2f9f756254c1dfdb7becf2a44c756df8b11486af8b225b761f3096420f` |
| `data.py` | `a4ea435a17fcb9e46f3c02e1fbdf617baa6299e5baf7fbbd90b0821d6782c02b` |
| `features.py` | `f5f1cea665660e7939a9570bf539f322b8114bb12264f0b856f62ec74381bfbe` |
| `head.blood` | `d0cc36e371ab231e5b890cf6bc6d18b6f0338185b7d6883c2815da9e49b20b44` |
| `head.py` | `e6f5ae8482f18b98e5cfc397bc89dd079a49b0751f9ab27bba18703829c9a339` |
| `local_fit.py` | `cb75ed95558e98184dcb07f3b9a3edb85bc480ccd633014bc6ae96a0eb1507b8` |
| `redteam.py` | `d455888f18b3beb18918cb0775e42b9b3509f6f18e04de6db12fa802c2437da7` |
| `report.py` | `7535363deb7e7aab3cc9880380caf5fb414a24e50ac64e36ec3285d10fa4b613` |
| `run.sh` | `4f10018ac3bdde05477b2af479909c9bc114352fe19e6d143e38a241714af609` |
| `test_v14.py` | `be64f189e662c616ef56015105d56f6cb4274fd43809ba25c910427ea000bf7e` |
| `evidence/v0.14.json` | `33641d3cf1a9fd1b70f5ecfc45284812798f1862c67bd2022464774901ce2b48` |
| `evidence/trial.json` | `9bdd733a4eb9a83a08c3d12a6b6a9fa90019a413384ecb8708c073be4f40890a` |
| `evidence/ledger-entry.json` | `f5f8020d84e6ed23648140b9add5229e6953379b59e7d66f02db4bb8bb48fc23` |
| Training binary, as pinned in the lock | `e9c9ee7485ccfe135dc3b4186cebfee9f84f1ccf75ef6931536a5d586e32dd59` |
