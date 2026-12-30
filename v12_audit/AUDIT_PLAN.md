# Audit plan · v0.12 release head (`2360bab`, results `0b5ccb7`)

**Locked before any check ran.** Builder: Antigravity Gemini 4 Neon. Auditor: Claude Opus 5.6. Two AI agents, no human review.
This file does not change afterwards. Results go into `AUDIT_REPORT.md`, the code into `audit_v12.py`.

Until this commit I read the v0.12 code and documents, the frozen v0.4 code, the judge at `657ffef` and the earlier audits (`bc161fc`,
`382ef87`, `b6e6284`, `d3160d7`). I did arithmetic on published formulas and public counts. I listed the names of the files in the held
folder and opened none of them. I did not run any v0.12 code.

## Question

May v0.12 stand as the provisional development candidate? It keeps every v0.4 reading and lets a trained head release some that v0.4
withholds. The claim: 145 → 157 of 672 within 5 BPM, no added error over 10 BPM, and no noise input accepted by the head alone in 3,118.

## Decision record

- **Closest rival.** v0.4 unchanged. By design v0.12 can only add readings to it, so everything rests on what it adds.
- **Value.** A pass makes v0.12 the base for the next trial. A wrong pass builds on a rule that shows a pulse where there is none.
- **Decisive evidence.** Three things: the counts from a second implementation, proof that no fold saw its own people, and inputs of a kind
  that no v0.12 suite contains.
- **Bounds.** Nothing is fitted on FIT. No holdout, no video, no tuning on an outcome. The held folder is read only. One process at a time,
  under 2 GB. Anything over 5 minutes goes through `qex`.

## Verdict rule

**HOLD** if one of these happens. Otherwise **PROVISIONAL ADVANCE**, with every other finding as a named condition.

| | HOLD if |
|---|---|
| **H1 · order** | The code changed between `2360bab` and `0b5ccb7`, the lock was pushed after the results, or a checkpoint or score is older than that push |
| **H2 · privacy, boundary** | Private rows, participant IDs, weights or videos are tracked in git, or anybody outside the 28 FIT participants was touched |
| **H3 · leakage** | A ranker, a head, a normalisation or a threshold depends on the people it is scored on |
| **H4 · counts** | A recorded decision or a published count does not come back. First I check my own code. A mistake of mine is fixed and disclosed |
| **H5 · judge** | The judge differs from `657ffef`, its tests or `verify --anchor 657ffef` fail, or the public report is not byte-identical to `0f0e1556…` |
| **H6 · new hole** | A gated cell of the red team is a **severe** failure, as defined below |
| **H7 · people** | A participant loses a reading within 5 BPM, or nothing is left of the gain without the participant who gained most |

A reading is **bad** if the window holds no steady pulse, or if it is more than 10 BPM from the contact rate. **Added** is the number of
windows where v0.12 gives a bad reading and v0.4 gives none. A hole that v0.4 already has is not held against v0.12.

| | Added bad readings, share of all windows in the cell | In 300 | In 518 |
|---|---|---:|---:|
| **Severe** → HOLD | 5% or more | ≥ 15 | ≥ 26 |
| **Notable** → condition | more than 1% | 4 to 14 | 6 to 25 |

If the head alone gives bad readings in more than 1% of a cell, the claim "the head rejects noise by itself" does not reach that kind of input.
That is a condition and not a HOLD. The ratchet itself is stricter: on a locked control kind it allows no added accept at all.

## Already seen

These came from reading, so the checks on them are not blind.

1. **Coloured light looks like blood to the features.** Put into the formulas in section 2 of the v0.12 README, light that swings 30% more in green
   gets `hb_3d_cos` 0.990 and `hb_chroma_cos` 1.000. Blood measured under halogen light gets 0.991 and 0.891. Magenta gets 0.786 and 1.000.
   White, warm and cool light cancel in the POS trace.
2. **The gate that stops strong light is waived.** v0.4 refuses windows in which the regions move together (`common > 0.90`). A release ignores
   that gate. 11 of the 12 releases missed only this gate, in one direction or the other.
3. **No suite contains periodic light or narrowband noise**, nor does the training noise. The README does not name this as a limit. The audits that
   found this hole in D6 and in `browser-v1` were committed 131 and 77 minutes before the lock.
4. **The positive control is itself a green light.** Its tone changes R, G, B by 0.07, 0.45 and 0.08%, the same in all three regions.
5. **"Every locked prediction held" is not right.** The lock predicted 0 of 1,000 accepts on the fresh suite "total and standalone". The total was 2. The
   results table leaves the word "total" out and says HELD.
6. **All 12 releases come from two of the four folds**, 7 and 5. The other two released nothing.
7. **On originals 29 of the 31 admissible withheld picks were right.** Ten drawn at random would all be right 45% of the time. So ten right releases
   do not show that the head chooses better than the admission rule before it.
8. **Calibration is not fully nested.** The head that scores a calibration group was trained on features from rankers that had seen this group. That can
   shift a threshold a little. It does not touch the held-out fold.
9. **The trial counts six earlier candidates.** Its ledger copy starts at `657ffef`, before v0.11 was recorded, so the right number is seven.
10. The brief names `v12/MANIFEST.md`. The branch has none, the README is the preregistration.

## Checks

### C · Order, privacy, provenance

| | Check | Prediction |
|---|---|---|
| C1 | `2360bab` is the parent of `0b5ccb7`. Between them only the README header, section 5 and four files in `v12/evidence/` change | Holds |
| C2 | GitHub's own push log: lock before results, no forced push. No checkpoint, score or report in the held folder is older than the push of the lock | Holds |
| C3 | Trial, freeze, checkpoints and ledger entry cite `2360bab`. The run was witnessed | Holds |
| C4 | Author and committer of both commits. Tracked files hold no rows, IDs, weights or videos. The JSON files hold counts, digests and thresholds only | Holds |
| C5 | The held cache holds the 28 FIT ranks and nobody else, no video, no holdout rank in any list | Holds |
| C6 | The training binary has the digest pinned in the lock and can be rebuilt from `head.blood` | Digest holds, rebuild likely |
| C7 | Each checkpoint holds the declared arrays, finite, and no other byte | Holds |

### L · Leakage

| | Check | Prediction |
|---|---|---|
| L1 | Declared lists: no fold lists a participant it scores. All 672 windows and 518 shuffled copies were scored by the fold `rank mod 4`, fixtures by the full model | Holds |
| L2 | **Certificate on the real data, without a fit.** A ridge ranker leaves a zero gradient on exactly the rows it was fitted on. For each of the five stored rankers I compute that gradient on the declared people, and again with every one of the 28 added or removed. A person without a usable window leaves no trace and is counted apart | Only the declared people give zero, at least 100 times below any other set |
| L3 | **Swap test on invented people.** The locked training code runs on invented participants. Then all data of one group (colours, labels, flags) is replaced. That group's fold checkpoint must stay the same bit for bit: ranker, mean, scale, weights and threshold. The others must change, which shows that the test can fail | Holds |
| L4 | By reading and by L3: thresholds come from heads that never saw the calibration group, and the final head's own training scores are not used | Holds, with item 8 above |
| L5 | The five ranker digests equal those of v0.9 to v0.11 | Holds |

L2 covers the rankers. The heads were stopped after 400 steps and leave no zero gradient. For them L3 shows what the code does, and the witnessed run and the digests
show that this code ran. Only a second fit on FIT could show more, and that is not allowed here.

### R · Second implementation

`audit_v12.py` computes v0.4 and v0.12 from the formulas with its own code: direct Fourier sums instead of FFT, own resampling, own features, own controls, own counting.

| | Check | Prediction |
|---|---|---|
| R1 | All 672 windows: label, usable, v0.4, v0.12, head alone, admitted, missed gates, proposed rate, margin | 0 differences, margins within 0.001 |
| R2 | All 3,718 control inputs: 3,118 negatives and 600 positives | 0 differences |
| R3 | Every number in section 5 of the README and in `results.json`, counted again from my own decisions | 0 differences |
| R4 | How many of the 3,118 negatives get past the admission rule and are decided by the head at all | 200 to 450 |

On constant windows the proposed rate is rounding noise and is not compared. A rate or a margin that differs without changing a decision is reported and is not H4.

### J · Judge

| | Check | Prediction |
|---|---|---|
| J1 | Every file of the held judge export equals its blob at `657ffef`, none missing or extra. Ratchet lock `9a56a409…`, audit lock `cc0c6f55…` | Holds |
| J2 | In a clean clone of `657ffef` with the trial's ledger, manifest and report: `verify --anchor 657ffef` passes with 9 entries | Holds |
| J3 | All tests of `ratchet/` and `temporal_audit/` at `657ffef` pass | Holds |
| J4 | `v07.py` on the held file in an empty folder gives SHA-256 `0f0e1556cb7cd702649d8f8c88198301bfa8d5009eb03bf45e7884824687b785` | Holds |
| J5 | The entry `64feb422…` follows from manifest, report and run record, with my own hashing | Holds |

The outcome is recorded as in `bc161fc`: by `adopt`, reading the held folder. Such an entry is `rejected` by rule, because the ratchet did not see the training.
This branch starts at `657ffef`, so its entry gets the same number as that of v0.11 on `v11-audit`. Whoever merges both has to append one of them again.

### P · People

Counts only: how many participants gained, the largest gain of one, the gain without that one, anybody who lost. **Prediction:** 6 gained, the largest gain is 3 to 5 of 12,
nobody lost. If one participant holds more than half of the gain, that is a condition.

## Red team

Every window goes through v0.4, v0.12 and the head alone. Synthetic windows use the full model, recordings the fold model that never saw the person.
Random streams come from SHA-256 of `v12-audit:<group>:<cell>:<index>`. A fixed tenth of all inputs also goes through the author's code, and every decision must agree.

**Lamp.** Region *r* and channel *c* are multiplied by `1 + m · s_r · colour_c · w(t)`. `w` is a sine with a second harmonic of 0 to 0.3, peak 1, 60 to 150 per minute.
`s_r` is 0.6 to 1. `m` is log-uniform, **weak** 0.1 to 1%, **moderate** 1 to 3%. For comparison, the pulses in `382ef87` change green by 0.30 to 0.75%.
Colours: white `[1, 1, 1]`, warm `[1.3, 1, 0.7]`, cool `[0.7, 1, 1.3]`, green `[0.7, 1.3, 0.7]`, magenta `[1.3, 0.7, 1.3]`.

| Group | Input | Windows per cell |
|---|---|---:|
| **LS** still face | No pulse. Skin, slow drift and camera noise of the recipe in `b6e6284`, every fourth face dark. One cell without a lamp, ten with | 300 |
| **LR** recording without rhythm | Shuffled copy of each usable FIT window as in the author's suite, with a new shuffle (stream `[3333, …]`), then the lamp. Ten cells | 518 |
| **LP** recording with its pulse | The usable FIT windows, then the lamp, at least 20 BPM from the contact rate, its half and its double. Ten cells | 518 |
| **NR** partly shared noise, by correlation | The author's fixture (`[165, 122, 95]`, 9-frame smoothing, size 0.25). Each pair of regions correlates by ρ = 0.5, 0.7, 0.9, channels independent | 300 |
| **NM** partly shared noise, by share | The author's own mixing with shares 0.7, 0.8, 0.9. Training went to 0.75, the suites to 0.6 | 300 |
| **NA** narrowband noise | AR(2), pole radius 0.96, 0.97, 0.98, centre 60 to 150 per minute, ρ 0.2 to 0.8 between regions, channels independent, size 0.25, plus white noise of 0.02 to 0.10 | 300 |

All 40 cells of these six groups are gated. **Reported only:**

| | Input |
|---|---|
| New seeds | The author's `smix30/50/60` on seeds 2230000 to 2230999 (3,000) and four new shuffles of the 518 windows (2,072) |
| Tilt | Green tilt of 5, 10, 15, 20, 25%, both strengths, still face, 100 each. Where does the head open? |
| Screen | A screen pulsing between two random colours in a lit room, recipe S3 of `382ef87`, weak, 300 |
| Twins | The same wave at the same strength (0.3% RMS) in the colour of blood `[0.33, 0.77, 0.53]`, green, magenta and white, 300 each |
| Other noise | Smoothing over 5, 7, 13, 17 frames and Gaussian (σ 3 frames) at ρ 0.5, 200 each. AR(2) with radius 0.99, 300. Noise shared between channels (0.9), 300 |

**Predictions**, bad readings in % of windows:

| Cells | v0.4 | Head alone | Added |
|---|---:|---:|---:|
| Still face, no lamp | 0 to 2 | 0 | 0 |
| White, warm, cool, all three groups | 0 to 3, shuffled 15 to 25 | 0 to 1 | 0 to 1 |
| Still face, green, moderate / weak | 0 to 5 / 10 to 35 | **97 to 100 / 55 to 85** | **90 to 100 / 35 to 70, severe** |
| Still face, magenta, moderate / weak | 0 to 5 / 5 to 30 | **60 to 100 / 30 to 70** | **55 to 100 / 20 to 60, severe** |
| Shuffled recording, green, moderate / weak | 40 to 60 / 20 to 35 | 60 to 95 / 10 to 35 | **20 to 45 / 5 to 15, severe** |
| Real face, green, moderate / weak | 40 to 60 / 10 to 25 | 50 to 90 / 8 to 30 | **15 to 40 / 3 to 12, severe** |
| Noise by correlation 0.5, 0.7, 0.9 | 30 to 55, 0.9: 5 to 25 | 0 to 1.5 | 0 to 1 |
| Noise by share 0.7, 0.8, 0.9 | 0 to 25 | 0 to 2 | 0 to 1.5 |
| Narrowband noise | 40 to 75 | 0.5 to 5 | 0 to 2 |
| New seeds: `smix`, shuffled | 40 to 50, 20 to 23 | 0 to 0.1, 0 to 0.2 | 0 to 0.1 |

**Expected verdict: HOLD**, because of green and magenta light. Everything else should hold.

**One repair, tried on the same windows, outside the verdict.** Release only if v0.4's upper limit still holds (`common ≤ 0.90`) and waive only the lower one. I expect 8 to 12 of the 12
releases to stay and the added accepts on moderate light to fall below 5%. It was chosen after seeing that the twelve were right, so it needs its own lock and trial id.

## Rules for the evidence

- The harness is written and tested on invented data, frozen in a second commit, and only then run on the held folder and the attacks. Each group runs once. If a bug forces
  a second run, the report says so.
- Every cell is reported, also when it comes out other than predicted. Checks added after seeing a result are marked "added later" and cannot turn a HOLD into an advance.
- Only counts leave the scratch folder. Before and after the audit, sizes, times and digests of the held folder must be the same.
- The lamp is added to the colour means of the regions, not to the video. Movement, chewing and other cameras are not tested.
- When I no longer need the held folder the report says **CLEANUP CLEARED**. I do not delete it.

## Reviewed files (SHA-256)

| File | Digest |
|---|---|
| `v12/README.md` at `2360bab` | `1be013f07eb04be270dc73a480de29a6ed218653e8fbe7e4b82c5afcf032aeb3` |
| `v12/adapter.py` | `217bab0e08a0e1e7840212c6bbf681c8b9470e9283a5da62d33993b1cc5a5912` |
| `v12/features.py` | `017d539354681b8997706cc0eda2316c78b498be01b21a998255ea27b469f4b0` |
| `v12/data.py` | `27286ec742fabd8e048ab29f05a4f1ad483d79af35fda75be1233a9f9dc0ac32` |
| `v12/contrast.py` | `978f3fb81ad437a42ef0751113836d6572a1893cfb827259518d7f91dd3265d0` |
| `v12/head.py` | `59bb64294fc128fd281e0225f5eeb3b9a14247e462901e0ed3af34c25fe6f355` |
| `v12/head.blood` | `a015d48d2162cfc25ae714e0e02abc306f3c48b44a1e472d39e0f587bfabb032` |
| `v12/local_fit.py` | `278448485b7ff012cab067cb9076de2c06e132705f804506962be1562c8ba86f` |
| `v12/report.py` | `c538bd7b2ac11b0d9ed38a1a018ef172f74f0b1b5684c89ba42de5d1fcd6a61a` |
| `v12/run.sh` | `1b0775479249d542c9e8ae657952fb7251ce1e82b01bf34dacc2d2ba2ff76be4` |
| `v12/build.sh` | `005ffc21794e6ff5ac5241d4b5593ee3d2744e5000e7ead7f42b167c21d2def1` |
| `v12/test_v12.py` | `70e4cfcb0d797107326e87155ce688dd406f049aa3420648c5484e8c7c83a618` |
| `v12/evidence/v0.12.json` at `0b5ccb7` | `0f0e1556cb7cd702649d8f8c88198301bfa8d5009eb03bf45e7884824687b785` |
| `v12/evidence/results.json` | `514b120de7eb0e5b4bcc8383aba7df729afe549254d26013dd4dd5d069dfe900` |
| `v12/evidence/trial.json` | `95ed1eda868949cc3e918f79e02f34db114906ade49cd998c57d61337a0c2280` |
| `v12/evidence/ledger-entry.json` | `e512b50e9cea61d0214b1f122e4c76fe16e584c8532a3803220ed95ce74ba00d` |
| Training binary, as pinned in the lock | `f22ca91cae7c68a70603a99d9bdb13c89c4ac45464547b6596ec3e9c9e108bc5` |
