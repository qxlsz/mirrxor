# Audit plan · v0.13 release head (`663b576`, results `522c71d`)

**Locked before any check on FIT data.** Builder: the `v13-blood` worker, another AI model. Auditor: Claude Opus 5.6. No human review.
This file does not change afterwards. Results go into `AUDIT_REPORT.md` and `counts.json`, the code into `audit_v13.py`.

Until this commit I read the v0.13 code and documents, the frozen v0.4 code, the judge at `657ffef` and the v0.12 audit (`825e88a`).
I listed file names in the held folder and opened none of them. I did not run any v0.13 code. I read three records that hold no FIT data:
GitHub's push log, the job queue's entries for v0.13, and the ledger at `657ffef`. I did arithmetic on published numbers and on the published twin recipe.

## Questions

1. Is the rejection right? v0.13 keeps every v0.4 reading and may release more. It released none: 145 → 145 of 672 within 5 BPM.
2. Why none? The author names one cause: weak green light in training overlaps with blood. No ablation tested this.
3. What does v0.14 need: a signal the face alone does not hold, another calibration, or a corrected mistake?

**Bounds.** Nothing is fitted on FIT, no video or holdout is touched, no threshold is proposed for use. The held folder is only read, under a
sandbox profile that blocks writes to it and all network access. Anything over 5 minutes, 2 GB or 2 cores goes through `qex`.

## Rules for the verdict

**REJECTED CONFIRMED** if X1 to X6 hold. Otherwise **DISCREPANCY**, with the numbers.

| | Holds if |
|---|---|
| **X1 · order** | Lock pushed before the first FIT file, code unchanged between the two commits, nothing outside `v13_blood/` changed |
| **X2 · privacy** | No FIT rows, participant IDs, FIT-trained weights or video in git. Only the 28 FIT participants in the cache |
| **X3 · leakage** | No ranker, head, scaling or threshold depends on the people it scores |
| **X4 · counts** | Every recorded decision and every published number comes back from a second implementation |
| **X5 · judge** | The judge equals `657ffef`. The public report is byte-identical to `0b123590…` |
| **X6 · red team** | All 76 cells come back with the same counts |

If something differs, I check my own code first. A mistake of mine is fixed and disclosed.

**Cause of the zero.** Several can apply. "Right pick" means: usable window, v0.4 silent, admitted, proposed rate within 5 BPM of contact. There are 35.
"5" is the lower end of the author's own prediction.

| | Applies if |
|---|---|
| **K1 · coding error** | The code departs from the locked formula or threshold rule (B1, B4), or a feature is reversed against every kind of false input (B2), or a scaling error puts more than a quarter of the right picks at the ±4 limit of a feature (B3) |
| **K2 · recipe error** | Twins contradict their label or the head's own constraint (B5), and make up more than a tenth of the top 1% of the lamp twins, which sets the lamp level (W3) |
| **K3 · threshold too strict** | One common shift of the five thresholds gives at least 5 right releases while every gate of the author still passes (W2) |
| **K4 · green overlap** | Without the green twins at least 5 right picks stand clear of all other false inputs, with them fewer than 5 (W3) |

I call the zero **fundamental** only if K4 applies, K1 does not, and no colour feature tells green light from real blood at equal strength with an AUC of 0.90 or more (S2).

**CLEANUP CLEARED** when every check that needs the held folder has run and the folder's digest is the same as before. A discrepancy I cannot explain holds the folder.

## Already seen

These came from reading, so the checks on them are not blind.

1. **Lamps set the threshold in two of five models only** (fold1, fold3). Shuffled copies set fold0 and full, smoothed noise set fold2.
2. **Three thresholds are about as high as in v0.12**: 4.03, 4.19 and 4.42 against 3.82, 3.60 and 4.76. The margin of the median right pick still fell from −2.26 to −5.01. So the scores fell too.
3. **A head that never reads passes the red team by construction.** The gate counts added bad readings. v0.4 itself would get 76 of 76.
4. **The head reads 0 of 600 clean tones.** v0.12 read all 600. No gate noticed, because "positives exact" counts v0.4's readings.
5. **Most colour features are one-sided.** Greener counts as more pulse-like, and the head cannot learn otherwise, since all weights are squared. Only `hb_3d_cos` also falls when light is greener than blood: 0.942 for
   pure green `[0.2, 1.3, 0.2]`, 0.990 for the green lamp. Such light makes up 1.4% of the training lamps. The red team has none.
6. **Blood measured under halogen light, `[0.33, 0.77, 0.53]`, looks less like blood than the green lamp on four locked features**: `hb_signed_chroma_lum` 0.295 against 0.314, `hb_gb_margin` and `hb_min_rb_margin` 0.31
   against 0.46, `hb_chroma_cos` 0.89 against 1.00. Its blue/green ratio of 0.69 also lies outside the range of the implanted pulses, 0.18 to 0.55.
7. **A slow heart at 50 to 54 BPM that is read as 55 is right, but its twin is labelled *no pulse*.**
8. **The patch files hold no background.** `v07/prepare_fit.py` stores 15 regions: forehead, two cheeks, and four cells of each.
9. The red-team colours are the training colours. Only the seeds are new.
10. The results table compares v0.12 and v0.13 on different windows, since the v0.12 numbers come from my own seeds.
11. The ledger entry counts six earlier candidates. v0.11 and v0.12 are missing from its copy, so the right number is eight.
12. `head.blood` says `H=16` in a comment. The code uses 12. The brief says `v12_blood/`. The folder is called `v12/`.

## Checks

### C · Order, privacy, provenance

| | Check | Prediction |
|---|---|---|
| C1 | `663b576` is the parent of `522c71d`. Between them only `RESULTS.md`, `counts.json` and `evidence/` were added. From `0b5ccb7` on nothing outside `v13_blood/` changed | Holds |
| C2 | Push log, file times and queue: lock, then cache, checkpoints, scores, red team, results. No forced push. One fit and one scoring run in the queue | Holds |
| C3 | Trial, freeze, scores and ledger entry cite `663b576`. The run was witnessed. Published files equal the held ones | Holds |
| C4 | Author and committer of both commits. No tracked file holds rows, IDs, weights or video | Holds |
| C5 | The cache holds the 28 FIT ranks and nobody else, no video | Holds |
| C6 | The training binary has the digest pinned in the lock and can be rebuilt from `head.blood` | Holds |
| C7 | Each checkpoint holds the declared arrays, finite, and no other byte | Holds |

### L · Leakage

| | Check | Prediction |
|---|---|---|
| L1 | No fold lists a person it scores. All windows and shuffled copies were scored by the fold `rank mod 4` | Holds |
| L2 | A ridge ranker leaves a zero gradient on exactly the rows it was fitted on. I compute it for the declared people and with each of the 28 added or removed | Only the declared people give zero |
| L3 | The locked training code runs on invented people. Then all data of one group is replaced. That group's fold checkpoint must stay the same bit for bit, the others must change. For each of the four groups | Holds |
| L4 | In the same runs: the rows that train an inner head must not change with the group it calibrates. This was the impurity of v0.12 | Holds, repaired |
| L5 | The ranker digests equal those of v0.9 to v0.12 | Holds |

### R · Second implementation

`audit_v13.py` computes v0.4 and v0.13 from the formulas with my own code. Its v0.4 part is the one from the v0.12 audit. It shares nothing with `v13_blood/` or `pulse/`.

| | Check | Prediction |
|---|---|---|
| R1 | All 672 windows: label, usable, v0.4, v0.13, head alone, admitted, missed gates, rate, margin | 0 differences, margins within 0.001 |
| R2 | All 3,718 control inputs: 3,118 negatives, 600 tones | 0 differences |
| R3 | Every number in `counts.json` and in the result tables of `RESULTS.md`, counted again from my decisions. The text statements in sections 2 to 5 as well | Counts hold. Some explanations do not |
| R4 | How many of the 3,118 negatives reach the head at all | 250 to 330 |

### J · Judge

| | Check | Prediction |
|---|---|---|
| J1 | Every file of the held judge equals its blob at `657ffef`, none missing or extra | Holds |
| J2 | Clean clone of `657ffef` with the trial's ledger, manifest and report: `verify --anchor 657ffef` passes with 9 entries. Its own tests pass | Holds |
| J3 | `v07.py` on the held file in an empty folder gives SHA-256 `0b123590b13974d1613decf83bacb3054fe9913aef3dd4b92ce3631ab5618193` | Holds |
| J4 | The entry `73681987…` follows from manifest, report and run record, with my own hashing | Holds |

### T · Red team

| | Check | Prediction |
|---|---|---|
| T1 | All 76 cells, 27,776 windows, rebuilt with my own generators and scored by my own code. Every count and every pass mark against the held file and `counts.json` | 0 differences |
| T2 | Can the gate fail? The same 76 cells for a head that never reads. How many windows reach the head at all | 76 of 76. Under 25% on still faces, 30 to 60% on recordings |
| T3 | Reported only. Light the suite lacks, on shuffled and real recordings, weak and moderate: pure green `[0.2, 1.3, 0.2]` and yellow-green `[0.7, 1.3, 0.2]` | The head alone reads pure green more often than `[0.7, 1.3, 0.7]`. Added bad readings stay under 5% |

### B · Search for a mistake

| | Check | Prediction |
|---|---|---|
| B1 | The 32 features from the formulas of section 3 against the code, on invented and real windows | Equal |
| B2 | For each feature the AUC of right readings of real faces against six kinds of false input: wrong picks and shuffled copies, smoothed noise, green, pure green, other colours, slow hearts | None reversed against all six. Two to five reversed against green, among them `hb_gb_margin` and `hb_min_rb_margin` |
| B3 | Share of right picks at the ±4 limit, per feature. Also the author's sentence that a lamp drives 17 rhythm features to "+4σ" | Under 5%. The sentence does not hold |
| B4 | Threshold in the checkpoint = highest pool level = rule in the plan. Without the extra 0.35 on the lamp level, still no release | Holds |
| B5 | Twins that contradict their label or the form of the head: slow hearts read within 5 BPM, and lamp colours at least as pulse-like as some implanted pulse on every colour feature. From the recipe alone the second kind is 0.02% | Under 1% of the lamp rows |

### W · Why zero

Rows here come from people whom the scoring head never saw, with the author's own twin recipe and seeds (rebuilt by my code, with the colour family noted). Smoothed noise, synthetic lamps and AR(2) noise get new seeds.

| | Check | Prediction |
|---|---|---|
| W1 | Right picks above each stored pool level alone, and above the highest level without the lamp pool | Without lamps 0 to 2 releases. With the level of the wrong FIT picks alone 3 to 8 |
| W2 | One common shift of all five thresholds, 0 to 12 in steps of 0.25. At each step: right and wrong releases, the 3,118 negatives, the 76 cells with the author's limits. This is tuned on the outcome, so it is an upper bound and no candidate | First right release at a shift of 1 to 2. At most 1 to 4 right releases with every gate intact |
| W3 | Which kind of false input stands in the way. For each kind: the shift at which 1% of its admitted rows would pass, and the right picks released there. The same for all kinds together and for all but green. Who fills the top 1% and 5% of the lamp twins | Green and greener twins fill at least half of the top 5%, slow hearts 10 to 30%. Without green still fewer than 5 |
| W4 | The same threshold rules applied to the final heads instead of the inner ones, on people they never saw | 1 to 3 lower in fold0 and fold2, within 1 in fold1 and fold3 |
| W5 | Share of the author's own implanted pulses, read at the right rate, that pass the stored thresholds | 0 to 5% |

### S · What the FIT files offer v0.14

| | Check | Prediction |
|---|---|---|
| S1 | Arrays, regions, rate and coverage of the patch files | 15 regions on the face, no background |
| S2 | Colour of real blood in FIT: red/green and blue/green of the pulse on right v0.4 readings, as quantiles. Then a lamp of the same strength on the same face at another rate, in six colours, and the AUC of every locked colour feature | Red/green 0.35 to 0.55, blue/green 0.45 to 0.75. Against green the best AUC is 0.55 to 0.75. Against magenta and white at least 0.90 |
| S3 | Same pairs, 12 cells: how uneven is the pulse over the face, compared with a lamp that is flat in each region, and with one that varies between cells | AUC 0.6 to 0.8 flat, 0.5 to 0.6 varying |
| S4 | The hard vetoes that the author proposes for v0.14, with the limits already in his plan: signs of the colour margins, red ≤ 0.18%, luminance ≤ 0.30%, half rate not stronger. How many right picks and how many lamps pass | 85 to 100% of right picks, but also at least half of weak green light |

### M · Mechanism on invented people

The locked training code on 28 invented people, two sets. Three arms: as locked, without green twins (picks 0 and 1, and screens greener than white), without any lamp twins. Reported: loss, pool levels, right picks above
the level. This is the only ablation possible without a second fit on FIT. It is synthetic, so W decides and M only supports or doubts. It also shows whether a rehearsal could have revealed the zero before the trial.
**Prediction:** as locked under 10% of right picks pass. Without green the lamp level falls by 0.5 to 1.5.

**Expected result:** REJECTED CONFIRMED. No coding error. The zero has several causes, and green overlap alone does not explain it.

## Rules for the evidence

- The harness is written and tested on invented data, frozen in a second commit, and only then run on the held folder. Each group runs once. If a bug forces a second run, the report says so.
- Random streams of my own come from SHA-256 of `v13-audit:<group>:<cell>:<index>`.
- Every check is reported, also when it comes out other than predicted. Checks added after seeing a result are marked "added later".
- Only counts and quantiles over at least 30 windows leave the scratch folder. No row, no ID, no weight, no number that belongs to one person.
- FIT has now been scored by nine candidates. W and S describe these 28 people. They choose nothing for use.

## Reviewed files (SHA-256 at `522c71d`)

| File | Digest |
|---|---|
| `PLAN.md` | `7f7ef66f9edeb2018ac20ee6706d9ce612af66ae7cab5a220adf55a3b558f8e8` |
| `RESULTS.md` | `a05f0b932f3f14864979895b5009dc282b888961b161483cd0e5f46410041db6` |
| `adapter.py` | `bbb98a5764e859b661dd317119765daff98be29f77843dd6d233aa2684903054` |
| `build.sh` | `47550d12dbfab0463698df5c40d4096efd1fdd325f7b986f75642e60f61894bb` |
| `contrast.py` | `d3ec7b4e4b3efca6e58efa6adeaad034c801ff3cb9d679ea45ff1a1b36cbce3a` |
| `counts.json` | `8c2f422151fe2d030e7efabb8f42523e8de36f5180c79a3433cd4444aea445c3` |
| `data.py` | `4699279612f3453cba824fc192866a3e89e377be25251197c4f223f60dce23c3` |
| `features.py` | `45a6a606147111171c6c9da0841e0590cd422e7c9fd8019a1b3841b3ccf499f6` |
| `head.blood` | `da0a2981d8743ad4f6245f97ee212dabc107fa20d876de577f318be16b1c6b59` |
| `head.py` | `166c5c0b075e74d9486f8b70a416bc58fb4c94e116aa474ef6c4536e6ce23249` |
| `local_fit.py` | `b14ad7ea84bdfea097938b3f5ca214b010dc9be2deff3e6e2345577c7fb85e9d` |
| `redteam.py` | `0beca6136c05a77f1e02aa139f9c95ce8510127723911f998095ce59aa2b0732` |
| `report.py` | `408cc001806a642e98e88119dd3f3da3d697b3ad86f36fb223f97a3bda08f965` |
| `run.sh` | `53ca67ca79af96dd7305ca8921368dd63decd99a22affb9b6777ca801e93586f` |
| `test_v13.py` | `0bd5d5e2de416d9be38b9f58340fb356d082b426f189cb82e6fde5723d081e34` |
| `evidence/v0.13.json` | `0b123590b13974d1613decf83bacb3054fe9913aef3dd4b92ce3631ab5618193` |
| `evidence/trial.json` | `45e2d537324c3b597298ee4c1195095f5a08cd30f8f1e42e0d90d64116abb6a7` |
| `evidence/ledger-entry.json` | `8d7fb27078a024951330007a4a0f6ba5fa4b32956bebe7fc9d42bcd4c6ba4c22` |
| Training binary, as pinned in the lock | `885b699bb1dbc424b9f7e57d926489c6684db83b30ebf792df0c87f6948dabc6` |
