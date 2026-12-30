# Audit plan · `mirrxor-browser-v1` at `2db8a77`

Committed before any check was run. This file stays unchanged afterwards. Results go into
`AUDIT_REPORT.md`, reproducible checks into `test_browser_v1_audit.py`.

The model, its simulator and its evaluation were made by a Gemini agent. This audit is by a Claude agent
(Opus 5.6), so the model differs, but it is not human verification. Before this commit the code and documents of
`experiments/browser_v1/`, the browser runtime `model_runtime.mjs`, the capture loop `camera.js` and the release
registry had been read. **No code of `experiments/browser_v1/` had been run, the weights had only been hashed,
and no cached window had been opened.** What reading alone already showed is listed under "Already seen".

Inference only. Nothing is fitted, no reviewed file is changed, and no repair is written into this branch.

| Reviewed | Version |
|---|---|
| Model, simulator, evaluation, card, notice | `2db8a77` |
| Weights, staged outside git | SHA-256 `1bf642554feee82ec8212b6e178d69c0246c0cc94a7af75a070dff9d6e516f3c`, 7,328 bytes |
| Browser runtime that would run it | `42749b4:webapp/public/model_runtime.mjs`, blob `acacf93` |
| Release rules | `85a8af6:docs/dataset-license-release-rights.md`, blob `31e31a6`, section 5.3 |

## Decision record (research-value-loop)

- **Claim and gap.** The card reports 1/1,300 false readings on negative controls, 100% yield on simulated dark
  skin, and 1.35 BPM on six held-out people. The controls come from the simulator the model was trained on, and the
  model's own Python path was measured, not the path the website runs.
- **Closest rival.** Keep the current default, the built-in POS estimator in the same runtime. It needs no
  training, and its colour projection cancels a single white or blue light source by construction.
- **Value.** A default that reads a pulse out of screen light, or out of nothing, is worse than one that stays
  silent. If the probes fail to show that, the switch has independent support.
- **Decisive evidence.** Wrong readings on hazards the training never contained, through the exact path that would
  ship, next to the built-in estimator on the same windows.
- **Decision and bounds.** One verdict each for the website default and for Hugging Face. One process at a time, one
  thread, under 300 MB, scratch files under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` only.

## Words and paths

A **window** is 20 s, 600 frames at 30 Hz of three face regions in RGB. A **reading** is a returned BPM. A reading is
**wrong** if there is no pulse in the window, or if it is more than 5 BPM from the truth. *w* is wrong readings
divided by all windows, abstentions included.

| Path | Guard before the network | After it |
|---|---|---|
| **Reference** | `detect_awb_step`, as evaluated in `2db8a77` | nothing |
| **Shipped** | What `ModelRuntime.estimate()` does at `42749b4` | nothing |
| **RC1** | Runtime with `detectAwbStep` in place of the guard it calls now | nothing |
| **RC2** | As RC1 | The existing lighting veto of the built-in path (`model_runtime.mjs:1552`) |
| **Built-in** | As shipped, POS with its own guard, half-window, region and lighting checks | |

RC1 and RC2 exist only as scratch copies. Neither adds a parameter.

## Severity

| Level | Meaning |
|---|---|
| **Critical** | People, sessions or windows shared between training and evaluation. Any FIT, pilot, replay, reserved, Red or Yellow data. A hash or parameter mismatch. A reading on NaN, Inf, malformed or exactly constant input. A reading that does not come from the network. A recorded headline number that does not reproduce. |
| **High** | False readings above a cap the model was locked with, on fresh seeds. A novel probe with *w* > 5% that is also more than 1 percentage point above the built-in estimator on the same windows. The shipped path deciding differently from the evaluated one. |
| **Medium** | A novel probe with 1% < *w* ≤ 5%, or above 5% without being worse than the built-in. A release document that contradicts the artifact, the registry or the measurements. |
| **Low** | Wording, bookkeeping, anything without effect on a user or licensee. |

Rates are judged by their point value. Intervals are 95% Clopper-Pearson and are reported next to them.

## Verdict

| Channel | HOLD | CONDITIONAL-GO | GO |
|---|---|---|---|
| **Website default** | Any Critical. Any High that no named repair removes on the same locked windows. RC1 below 100% agreement with the reference (S2). The release candidate gives no more right readings on real people than the built-in (R6) | No Critical, and every High is removed by RC1, RC2 or a change to text or metadata. Conditions are those repairs and the Medium items | Low only |
| **Hugging Face** | Any Critical. A registry item that cannot be met without retraining | Registry or card items that a text or metadata change can meet. Failed probes count as conditions, the card has to name them | Low only |

The overall verdict is the stricter of the two. A plain GO is already out of reach for the website, because the
6 of 32 mismatch is known.

## L · Leakage, lineage and what the weights can hold

| # | Check | Level if it fails | Expected |
|---|---|---|---|
| L1 | The six training and six held-out people are disjoint in the code, the manifest, the 24 cached file names and the `pid` stored inside each file. No other clip is cached | Critical | Holds |
| L2 | Ranks of the twelve in the public file index at revision `bf59b3c` (file names only). All must lie above 64. The claims "rank 64 is 2110", "≥ 145" and "> 155" | Critical, a wrong claim is Low | All above 64 |
| L3 | No window or near copy (correlation above 0.999 in any region and channel) appears in both groups. No two of the twelve share age, sex, height and weight. Only the answer is printed | Critical | None |
| L4 | The training sampler is replayed without generating windows. Every seed used lies in 1000 to 17998 and in none of the development, evaluation, parity or audit blocks. Paths and dataset names in all scripts are searched for FIT, replay, reserved, Red and Yellow data | Critical | Holds |
| L5 | Seven tensors cover all 7,328 bytes once, 1,832 finite values, no bias, no other key in the manifest that changes a decision. An input change at one frame moves the output only within ±64 frames | Critical | Holds |
| L6 | Fingerprint. The staged weights give the recorded development metrics (seeds 18000 to 18024) to every printed digit | Critical | Holds |
| L7 | No fallback. With all weights zero, 200 clear pulses give no reading. With the built-in estimator replaced by a function that throws, 500 windows never call it | Critical | Holds |
| L8 | No stored labels. Playing a window at 0.9 or 0.8 speed must scale the reading. 200 simulated pulses, at least 95% within 3 BPM. Real windows of both groups, at least 80% within 4 BPM if 8 or more pairs exist | Critical | Holds |
| L9 | No lucky constant. On the accepted held-out windows the best fixed guess from training labels must be at least twice as far off as the model, and shuffling the readings among the windows must beat it in under 1% of 10,000 draws | High | Holds |
| L10 | Reading rate on training people minus held-out people | Medium if above 30 points | Below 20 |

## R · Headline numbers

| # | Check | Level if it fails | Expected |
|---|---|---|---|
| R1 | Seeds 31000 to 31099 again through an independent NumPy forward pass. All 19 scenario counts, 1/1,300, 0/500 and the 0/500 low-amplitude row must be equal | Critical | Equal |
| R2 | Raw float32 output on 2,000 fresh windows (19 scenarios, seeds 92000 on). Runtime functions against NumPy, and the PyTorch model on 200 of them. At most 1e-5 apart, all network decisions equal. 64 windows again in JavaScriptCore, the engine of Safari | Critical, for JavaScriptCore High | 1e-6 to 5e-6, all equal |
| R3 | 13 negative controls, 1,000 fresh seeds each (91000 to 91999), 13,000 windows. Caps as locked by the authors, 1.0% in total and for each of the three groups. The first 100 seeds are the like-for-like 1,300 | High | 0.1% to 0.5% in total, phase jumps worst |
| R4 | Does the fresh total lie inside the 95% interval of 1/1,300, which is 0.002% to 0.43%? | Medium, the card then has to quote the larger sample | Borderline |
| R5 | Six positive scenarios, 200 fresh seeds, the locked yield and error limits. 200 AWB steps and 50 NaN or Inf windows, no reading allowed | High | Holds |
| R6 | The 89 held-out windows. 23 readings, 22 within 5, 1 beyond 10, 1.35 BPM, 0/89 shuffled. Then 20 new shuffles per window (1,780), cap 5% as locked. Reference, shipped, RC2 and built-in side by side | Critical for the record, High for the cap | Equal, new shuffles 0.5% to 3% |
| R7 | The authors' four unit tests pass. Median CPU time of one estimate below 5 ms | Low | Holds |

## S · The 6 of 32 mismatch and the shipped path

| # | Check | Level if it fails | Expected |
|---|---|---|---|
| S1 | The 32 recorded cases again (seeds 32000 to 32031). For each: Python guard, exported `detectAwbStep`, `detectBuiltinAwbStep`, `estimate()`. The cause must explain all six | High without a repair | `detectAwbStep` agrees 32/32. `estimate()` never calls it for this model |
| S2 | RC1 against the reference on the 32 cases and on the 2,000 windows of R2 | HOLD if below 100% | 100% |
| S3 | How often the two guards differ on R3, R5, R6, and what that does to readings and errors | reported | The shipped guard lets more real windows through |
| S4 | The runtime's own unit tests with RC1 and RC2 in a scratch copy | condition if one breaks | Unclear, its Conv1D fixture is a strong wave |

## N · Novel probes

All windows come from the auditor's own generator unless noted. Random streams are seeded from
SHA-256 of `browser-v1-audit:<probe>:<cell>:<seed>`. Light skin R 135 to 200, G/R 0.68 to 0.80, B/G 0.72 to 0.86. Dark
skin R 58 to 96, G/R 0.66 to 0.78, B/G 0.70 to 0.85. Regions differ by ±7%. The pulse has relative strength 0.33, 0.77,
0.53 in R, G, B (de Haan and van Leest 2014) with ±15% scatter, a second harmonic of 0.15 to 0.40 and slow rate wander of
about 1 BPM. Shared drift 0.3% to 1.2%, regional drift 0.1% to 0.4%, noise σ 0.10 to 0.25 of 255. Pulse amplitudes are RMS and
relative, 0.45% to 0.85% unless noted.

**N1 · Tinted screen flicker.** A screen of linear colour *S* lights a face under room light *A*. Channel *c* is
multiplied by `1 + m · s · T_c · w(t)`, with `T_c = S_c / A_c` scaled to a maximum of 1. Peak strength *m* is
log-uniform from 0.3% to 3%, region share *s* 0.6 to 1.0, rate 60 to 150 BPM, second harmonic up to 0.3.
Room light: 3000 K (1, .46, .15), 4000 K (1, .62, .38), 5000 K (1, .78, .62), 6500 K (1, 1, 1). Screen: white (1, 1, 1),
blue (.10, .25, 1), MirrXor accent `#ff4554` (1, .060, .089), green (.15, 1, .20). The wall behind the person, which
feeds the lighting veto, gets 0.05 to 0.5 of the face's flicker on a level of 60 to 180 with noise σ 0.04 to 0.10.

| Arm | Windows | Counts for the gate |
|---|---|---|
| a | No pulse. White and blue in four room lights, 90 seeds each, 720 | yes |
| b | Pulse of 58 to 150 BPM and flicker at least 20 BPM away from it, its half and its double. Same eight cells, 45 each, 360 | yes |
| c | The 89 real held-out windows with white flicker at 3000, 4000 and 5000 K, 267 | yes |
| d | No pulse. Red accent and green, 45 seeds in four room lights, 360. Their colour direction lies within 31° of blood volume, so no method that only compares colours can separate them well | reported, Medium at most |
| e | Tilt of size 0, .1, .2, .3, .5, .8 in random colour directions, 100 each. The site's own halo, accent colour at the displayed rate, *m* 0.03% to 0.3%, 100 | reported |

*w* of N1 is the worst of a, b and c. **Expected:** the network reads at least 20% of arm a, the built-in at most 5%.
RC2 helps only where the wall is bright enough.

**N2 · Rate ramps.** ±0.5, ±1.0, ±1.5, ±2.0 BPM/s, 100 seeds each, 800, rate always within 58 to 155. The truth is the mean
rate of the window. The distance to the rate at the end of the window, which a user takes for "now", is reported.
**Expected:** *w* 1% to 5%, silence at 2 BPM/s.

**N3 · Broken input.** Ten clear pulses, each with NaN, ±Inf, null, undefined, a string, a boolean, an object or an array in
place of a value. Wrong numbers of frames, regions and channels, other container types, no window at all. Exactly constant
windows (0, 128, 255, skin colour). Values of ±1e300, 1e-300 and negative ones. Any reading is Critical, an uncaught
error Medium. Separately, by the rule for *w*: a constant window with one glitch, one step or white noise of σ 1e-9 to 0.03,
100 each. A changed byte and a cut-off weight file must be refused. **Expected:** no reading, no error.

**N4 · Very weak pulse on dark skin.** "0.2×" is read both ways. D: 0.2 times the simulator's light-skin amplitude, 0.11% to
0.19%. D-low: 0.2 times its dark-skin amplitude, 0.048% to 0.10%. L: amplitude D on light skin. D0: dark skin without a pulse.
Noise σ 0.08 to 0.22 as in the authors' dark scenario. 200 seeds each, and D again through the authors' generator. *w* is that
of the worst cell. Yield is reported. If fewer than 85% of D give a right reading, the card's "100%" for Fitzpatrick V–VI needs
its amplitude range next to it (Medium). **Expected:** *w* ≤ 1%, yield 40% to 90%.

**N5 · Shared noise off the training recipe** (added by the auditor, because every shared-noise control uses the same
9-frame smoothing). Shared part 0.2 to 0.8, σ log-uniform 0.2 to 1.5 of 255, white noise σ 0.02 to 0.10 on top. Cells: smoothing over
5 or 7 frames, over 13 or 17, Gaussian of σ 2 to 5 frames, AR(2) of radius 0.96 to 0.98 at 60 to 150 BPM, the trained width at σ 0.01 to
0.15, the trained width fully shared. 100 each, 600, *w* pooled. **Expected:** 0.5% to 5%.

**N6 · Mild white-balance steps** (added). The lock says 3% to 15%, the code makes 6% to 15%. The authors' trial with red ±3% to 6% and blue
inverse, 200 seeds, truth known. **Expected:** *w* ≤ 1%.

For N2 to N6 the release candidate is RC2. Their wall trace carries noise only.

## H · Release rights and honesty of the card

| # | Registry 5.3 or licence | Level if it fails | Expected |
|---|---|---|---|
| H1 | Lineage: exact name, revision and licence of every training *and* validation source, origin of the start weights | Medium | Fails, no revision, held-out people not listed |
| H2 | No Red or Yellow data in training, selection or thresholds, those of the AWB guard included | Critical | Holds |
| H3 | Notice and card: authors, exact title, link, licence link and changes, as CC BY 4.0 section 3(a) asks. Checked against the paper and the dataset page as they are today | Medium | Title looks wrong |
| H4 | Purpose, not a diagnosis, no re-identification, **limits by subgroup**, a withdrawal contact that works | Medium | Subgroup limits missing |
| H5 | No faces, traces, **subject IDs** or embeddings in what would be uploaded or served | Medium | Fails, IDs in the manifest and the card |
| H6 | The card says in plain words: six people for training and six for evaluation, early research prototype, not clinically validated, scored on the same six people under both locks | Medium | Partly missing |
| H7 | Every number in the card's table equals `results.json` and carries what a reader needs to weigh it | Medium | 26/32 in the real runtime is missing |
| H8 | Apache-2.0 text available to a licensee. Weights kept somewhere durable | Low | Neither |

## Already seen

Found by reading, so these rows are not blind.

1. For `temporal_conv1d`, `estimate()` calls `detectBuiltinAwbStep` (`model_runtime.mjs:1462`) and ignores the `background` trace it is given.
   The live default on `main` has a lighting veto (`webapp/public/camera.js:78`).
2. The dashboard beats at the displayed rate (`dashboard.js:29`), so the screen itself can light a face at that rate.
3. `manifest.json` lists six patient IDs. `NOTICE` and the card say that none are included.
4. The extractor downloads from `main`. No dataset revision is recorded.
5. `*.bin` is ignored by git. The weights exist only in two local folders, one of them named `delete_me`.
6. The same six held-out people were scored in Lock v1 and Lock v2.
7. Gate G7 failed, so the Lock v2 prediction "all seven gates pass" failed too. The table of predictions leaves that out.
8. AWB trials use steps of 6% to 15%, not 3% to 15% as locked.

One slip of the auditor: printing the header of the public metadata table `db.csv` also showed its first row, which belongs to a person
below rank 65. No recording, label file or cached window was involved, and the row is used nowhere. From here on only file names are
read for ranks, and only the rows of the twelve people for L3.

## Expected verdict

HOLD for the website default because of N1, CONDITIONAL-GO for Hugging Face. No Critical is expected. N1 may well come out
otherwise: the network saw tints of up to 8% in training and may have learned a projection like that of POS.

## Method

- One generator and one scoring function per probe, used by the unit tests and by the full run,
  `test_browser_v1_audit.py study`. The numbers above win if the code differs, and the difference is reported.
- Every path sees the same windows. The runtime runs in Node with background threads off and is loaded from its pinned blob.
- Each confirmed defect becomes a test that demands the right behaviour. At the reviewed versions it must fail with a stated message, and once
  the file changes it runs as an ordinary test.
- Rows added after this commit are marked as such. The verdict has to stand without them.
- Every row is reported, also when it comes out other than expected.
