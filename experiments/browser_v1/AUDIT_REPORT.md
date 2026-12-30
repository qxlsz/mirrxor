# Audit report · `mirrxor-browser-v1` at `2db8a77`

**Verdict: HOLD.** Do not make the model the default on `mirrxor.com`, and do not publish the weights yet.

The recorded numbers are real and reproduce exactly. But the network takes weak flickering light for a pulse. On
simulated faces without a pulse, under faint white or blue screen flicker, it gave a reading in 542 of 720 windows
(75%), the current default in none. On real faces under weak white flicker it gave 5 right and 29 wrong readings, the
current default 31 right and none wrong. The repairs named in the plan are not enough. The model needs retraining, and
the cause is known.

| Channel | Verdict | Why | What changes it |
|---|---|---|---|
| Website default | **HOLD** | N1, weak light read as a pulse. High, and no repair in the plan removes it | Retrained weights that pass N1 on fresh seeds, plus conditions 2 to 5 |
| Hugging Face | **HOLD** by the letter of the plan | N3, readings on negative colour values count as Critical | Condition 4, then the text changes in 6 to 8 |

The Hugging Face verdict rests on a row I drew too wide. No camera delivers negative colours, and the readings had the
right rate. I do not loosen a locked rule after seeing its result. On substance it would be CONDITIONAL-GO with the
light failure named in the card. I would still wait for the retrained version, because the failure concerns the
model's main claim.

Plan and rules were locked in [`AUDIT_PLAN.md`](AUDIT_PLAN.md) (`1873b43`) before any check ran. Inference only,
nothing was fitted. The auditor is a Claude agent, the authors' was a Gemini agent. This is not human verification.

## What holds

| Claim | Result |
|---|---|
| 1/1,300 false readings, 0/500 on shared noise | Reproduced exactly, all 19 scenarios. On 13,000 fresh windows 13 false readings, 0.10% (0.05% to 0.17%), 0 to 4 per block of 1,300. 0/5,000 on shared noise, also without any guard |
| Shared-noise blind spot of v0.11 closed | Yes, also off the training recipe: 0/600 over four other shapes, a quieter level and fully shared noise |
| Browser equals Python | Bit for bit on 2,000 fresh windows in Node and on 64 in Safari's engine. PyTorch differs by at most 6.8e-6 on 200, all decisions equal |
| Held-out people | 23 readings in 89 windows, 22 within 5 BPM, 1.35 BPM, 0/89 shuffled. With 20 new shuffles per window 7/1,780, 0.39% |
| No leakage, no stored answers, no fallback | Confirmed, see the row table |
| Weak pulse on dark skin | At 0.2 times the usual amplitude 192/200 right, none wrong. At 0.2 times the already reduced dark-skin amplitude 126/200, none wrong. The current default reads 7 and 0 |
| Rates that change by 0.5 to 2 BPM/s | 6/800 wrong. At 2 BPM/s it mostly stays silent |

The network adds something real and is worth repairing. On the held-out people it reads 22 windows correctly and 1
wrongly, the current default 12 and 0. The untrained POS wave under the network's own guard and decision rule also
reaches 12, so the gain comes from the network and not from a looser rule.

## The blocker: weak light is read as a pulse

Wrong readings in percent of all windows, with 95% intervals. RC1 is the browser with the evaluated guard, equal to
the path behind the recorded numbers. RC2 adds the lighting veto of the built-in path. "Current default" is the
built-in estimator on `main` (`19f8449`). The version named in the plan (`42749b4`) gives the same zeros in a, b and
c.

| Probe N1 | Windows | Browser at `42749b4` | RC1 | RC2 | Current default |
|---|---:|---:|---:|---:|---:|
| a · no pulse, white or blue flicker | 720 | 77.9 | **75.3** (72 to 78) | **46.7** (43 to 50) | **0** (0 to 0.5) |
| b · simulated pulse and flicker | 360 | 0.6 | 0.6 | 0 | 0 |
| c · the 89 real windows with white flicker | 267 | 16.9 | 10.9 (7 to 15) | 2.6 (1 to 5) | 0 (0 to 1.4) |
| d · no pulse, flicker in the site's red (reported only) | 180 | 36 | 36 | 36 | 91 |
| d · no pulse, green flicker (reported only) | 180 | 86 | 81 | 16 | 16 |
| e · no pulse, the site's own halo (reported only) | 100 | 14 | 14 | 14 | 14 |

A live face always has a pulse, so what matters most is what happens when both are there. Right / wrong readings:

| Pulse and flicker together | Windows | RC1 | RC2 | Current default |
|---|---:|---:|---:|---:|
| Real faces, white flicker (c) | 267 | 5 / **29** | 5 / 7 | 31 / 0 |
| Simulated pulse as planned (b), 0.45% to 0.85% | 360 | 216 / 2 | 216 / 0 | 359 / 0 |
| Half that strength (added after the lock) | 360 | 162 / **52** | 162 / 22 | 345 / 0 |
| A quarter (added after the lock) | 360 | 80 / **141** | 80 / 81 | 176 / 0 |

Nearly all wrong readings have the rate of the light. The veto helps only where the wall behind the person is lit
brightly enough.

**Colour hardly counts** (added after the lock). One heartbeat-shaped wave, once in blood colour and once as light,
same mean strength. Share of windows with a reading, RC1:

| Strength, RMS | 0.1% | 0.2% | 0.4% | 0.8% |
|---|---:|---:|---:|---:|
| Blood colour, a true pulse | 100 | 100 | 100 | 97 |
| Grey light | 98 | 97 | 97 | 78 |
| White light in a warm room | 100 | 98 | 95 | 2 |
| Blue light | 98 | 97 | 88 | 0 |
| Current default, blood / any of these lights | 65 / 0 | 100 / 0 | 100 / 0 | 100 / 0 |

Up to 0.4% the network treats light like blood. Above that the guard in front of it stops strongly coloured light.

**What it goes by instead** (added after the lock). In `physics_sim.py` pulses and the only periodic light control
differ in four more ways than colour. I gave the authors' grey light control the traits of their own pulses, using
their constants. The colour stayed the same. 300 windows each, RC1:

| The authors' light control | Readings |
|---|---:|
| As recorded: strong (0.8% to 3%), no drift between regions, light rises fast, weak second harmonic | 0 |
| One trait changed: drift between regions · weaker (0.1% to 0.8%) · sign turned · harmonic of a pulse | 0 · 12 · 11 · 2 |
| Weaker, with drift between regions | 106 |
| The same, sign turned | 202 |
| The same, with the harmonic of a pulse | **269** |

So the recorded 0/100 on periodic light shows that the simulator's two classes can be told apart, not that the network
knows light from blood. The sign alone shows it too: a clear pulse turned upside down is read in 22 of 300 windows,
the right way up in 300. Real faces always drift differently from region to region, and that makes the network trust
the light.

**Repair.** Give every training pulse a twin with the same wave, strength, sign, harmonics, drift and noise in the
colour of light, labelled "no pulse". Then colour is the only thing left to learn from. Mix light into windows with
weak pulses as well, and into the training people's real windows. Add still faces with drift and noise but no pulse,
which the controls lack: there the network reads 35 of 4,000 windows (0.9%), the current default none.

**The current default is no clean reference either.** POS cancels a single white or blue light by construction, so it
could not fail arm a. On the authors' controls it gives 603 false readings in 13,000 (4.6%), the network 13. Most come
from strong tinted light (496 of 1,000) and phase jumps (95 of 1,000). The version in the plan gave 329, `ff241d9`
loosened it. It also reads red flicker, and the site's own halo at a strength of 0.03% to 0.3% in 14 of 100 windows.
That is outside this audit, but it is on `main`.

## The 6 of 32 mismatch

`detectAwbStep` is not at fault. It agrees with Python in 32 of 32 cases and on all 2,000 fresh windows. For this
model `estimate()` calls another function, `detectBuiltinAwbStep`, at `model_runtime.mjs:1462`.

| Case, seed | Evaluated guard | Guard the browser calls | Evaluated answer | Browser answer |
|---|---|---|---|---|
| 04 `pos_moderate_snr`, 32004 | passes | **stops** | 83 BPM | none, `awb_step` |
| 15 `neg_smix30`, 32015 | stops | passes | none, `awb_step` | none, `weak_signal` |
| 16 `neg_smix50`, 32016 | stops | passes | none, `awb_step` | none, `weak_signal` |
| 17 `neg_smix60`, 32017 | stops | passes | none, `awb_step` | none, `outside_band` |
| 18 `neg_illum_shared_band`, 32018 | stops | passes | none, `awb_step` | none, `weak_signal` |
| 27 `neg_smix50`, 32027 | stops | passes | none, `awb_step` | none, `weak_signal` |

One pulse is lost, five times only the reason differs. (`RESULTS.md:89` blames the wrong function, and its "2
positives and 4 negatives" belongs to the seeds of Lock v1.) The effect outside these 32 is larger. The other guard
counts a brightness change of 4% from one second to the next as a step (line 414), and ordinary slow drift does that:

| Windows | Evaluated, RC1 | Browser at `42749b4` and on `main` |
|---|---:|---:|
| Pulse with strong shared drift, right of 200 | 169 | **2** |
| Pulse with strong regional drift, right of 200 | 200 | **17** |
| Held-out people, right / wrong of 89 | 22 / 1 | 25 / 1 |
| Fresh negative controls, false of 13,000 | 13 | 29 |

The locked yield of 85% on both drift scenarios does not hold in the browser as it is. The repair is one word:

```diff
     if (this._bundle?.architecture === "temporal_conv1d") {
-      if (detectBuiltinAwbStep(rgb)) {
+      if (detectAwbStep(rgb)) {
```

`qxlsz/sprint-web-awb-parity-fix` (`cc08cc9`) found the same cause on its own and makes this change. I tested that
file: 32 of 32 cases and all 2,000 fresh windows agree with the evaluation. The one-word change alone also passes the
web branch's 14 unit tests for runtime, tracker and statistics. The built-in path keeps its guard.

One thing for later: the evaluated guard stops 50 of the 89 real windows, and with them 20 of the 42 that the network
alone reads correctly.

## Conditions, in order

| # | Change | Row | State |
|---|---|---|---|
| 1 | Retrain with colour twins, light over weak pulses, and still faces. Lock a gate for weak light first | N1, N4 | open, the blocker |
| 2 | `detectAwbStep` at `model_runtime.mjs:1462` | S1, S2 | ready on `cc08cc9`, checked here |
| 3 | Lighting veto for the network path, by the rule at line 1552 or a better one | N1 c | open. `sprint-web-flicker-veto` and `sprint-screen-glow-gate` work on vetoes, not tested here |
| 4 | Refuse colours outside 0 to 255 in `isValidRgbWindow` | N3 | open |
| 5 | Keep `weights.bin` somewhere durable. `*.bin` is ignored by git, so a deploy from the repository would ship a manifest without weights | H8 | open, two local copies, one in a folder named `delete_me` |
| 6 | Remove `train_patient_ids` from the manifest and the six IDs from the card. The weights hash stays the same and the bundle still loads | H5 | open |
| 7 | Correct the citation. Add dataset revision `bf59b3c` and the held-out source to the manifest | H1, H3 | open |
| 8 | Name the limits below in the card | H4, H6, H7 | open |

The next evaluation needs fresh seeds and new people. The present six have now been scored three times. The dataset
has 439 more people beyond the last one used.

## Release rights

Checked against section 5.3 of the registry, CC BY 4.0 section 3(a), the paper and the dataset page, all as of
2026-12-29.

| # | Result | Finding |
|---|---|---|
| H1 Lineage | **Medium** | Source and licence are named. No revision, `extract_mcd_green.py:31` downloads from `main`. `main` still is `bf59b3c`, so this can be filled in truthfully. The held-out source is missing |
| H2 No Red or Yellow data | holds | None in the scripts or in thresholds. The guard was tuned on synthetic data (`acd5fb3`) |
| H3 Attribution | **Medium** | Link, licence link and changes are there. The title is wrong. The paper is "Gaze into the Heart: A Multi-View Video Dataset for rPPG and Health Biomarkers Estimation" by Egorov, Botman, Blinov, Zubkova, Ivaschenko, Kolsanov and Savchenko, doi 10.1145/3746027.3758255 |
| H4 Disclosures | **Medium** | Purpose, no diagnosis, no re-identification and a working contact are there. Limits by subgroup are missing. The dataset page says the data come mainly from Russia, and its metadata have no skin tone. It also lists commercial deployment without validation and ethical review as out of scope, which the owner should know before shipping |
| H5 No subject IDs | **Medium** | Six patient IDs in `manifest.json` and `MODEL_CARD.md:43`, while `NOTICE:23` and `MODEL_CARD.md:44` say none are included |
| H6 Plain limits | **Medium** | "6-subject", "experimental" and "not a medical device" are there. Missing: early research prototype, not clinically validated, same six people scored under both locks |
| H7 Numbers in the card | **Medium** | All equal `results.json`. Missing: 26/32 in the real runtime, which the card tells users to load, and any interval. 22/23 can be 78% to 99.9%, 0/89 up to 4.1% |
| H8 Licence text, storage | Low | No licence file in the repository. Weights in two local folders only |

Suggested text for the card:

> Early research prototype, not clinically validated. Trained on simulated data and six people, checked on six others
> from the same dataset and camera, who were scored under both evaluation locks. The dataset was collected mainly in
> Russia and records no skin tone, so results for dark skin are simulated only. Reads weak flickering light (screens,
> lamps) as a pulse. Do not use it near a changing light source.

## All rows of the plan

| Row | Result |
|---|---|
| L1 to L3 People | Disjoint in code, manifest, 24 file names and stored IDs. All twelve ranks lie between 144 and 161, far above 64. No shared or near-copied window in 8,010 pairs (highest correlation 0.991, from slow drift). No two of the twelve share age, sex, height and weight |
| L4 Seeds | The training sampler, replayed: 12,000 draws, seeds 1000 to 17991, none in an evaluation block |
| L5, L6 Weights | 1,832 values fill all 7,328 bytes, no bias, reach ±64 frames. They reproduce the training log to 14 digits |
| L7 Fallback | Zero weights give no reading, the built-in estimator is never called |
| L8 Stored labels | Slowed windows give the slowed rate in all 458 pairs, 58 of them from real people |
| L9 Lucky guess | A fixed guess from the training labels is 12.3 BPM off, the best possible one 6.7, the model 1.35. No shuffle in 10,000 was as good |
| L10 Training against held-out people | 34% against 26% read |
| R1 to R7 | Hold. Six positive scenarios within their limits on fresh seeds, no reading on 200 white-balance steps and 50 NaN or Inf windows, 4.2 ms CPU per estimate |
| S1, S2, S4 | Cause found, repair verified |
| N1 | **High** |
| N2 Rate ramps | Holds, 0.75% wrong (2% at 2 BPM/s). A reading lags the present rate by 5 BPM at 0.5 BPM/s and by 19 at 2 BPM/s, as any 20 s window does |
| N3 Broken input | 35 of 36 kinds give no reading and no error, damaged weights are refused. **Negative colours: 6 of 10 windows read, Critical by the plan** |
| N4 Weak pulse, dark skin | **Medium**, because 3 of 200 dark faces without a pulse gave a reading (1.5%). Yield as above |
| N5 Other shared noise, N6 mild white-balance steps | Hold, 0/600 and 0/200 |

Low, for the record: the lock says ranks ≥ 145 and > 155, they start at 144 and 155. Twelve of the 18 people in that
ID range were used, no rule is recorded. White-balance trials use steps of 6% to 15%, the lock says 3% to 15%. P1 is
called confirmed, but 4.02 ms lies outside its 2.2 to 3.8 ms. The failed Lock v2 prediction "all seven gates pass" is
missing from the list of predictions. The runtime check in `evaluate_browser_v1.py:185` points into another worktree
and is skipped silently when that is gone. `test_browser_v1.py:72` leaves a damaged bundle in a shared folder.

## Deviations and slips

- **An independent critic changed this report.** A second agent, of the same model family as the auditor, rebuilt the
  light probe from scratch before reading mine. It got readings on 86% to 100% of windows with weak grey flicker. It
  then found faults in my draft, which I checked and corrected: the built-in estimator in the plan was five minutes
  out of date (`main` changed at 17:43, the lock is from 17:48), so "the default reads none" was wrong on real people.
  White and blue favour POS, now said above. My pulses in arm b were too strong, so weaker ones were added. The colour
  table had compared unequal light. The columns for `main` in all rows come from that correction. The verdict stands
  with either version.
- My first pulse generator had the pulse upside down: light rose with blood volume. L7 exposed it before any row of N
  ran. I corrected it because blood absorbs light, and repeated L7 and L8. That mistake is also how the dependence on
  the sign was found.
- Without weight in the verdict, because added after the lock: A1 (colour and strength), A2 (still faces), A3
  (traits), A4 (weaker pulses), the current default on `main`, and two untrained comparisons. One of those keeps a
  network reading only if POS shows the same rate. It lowers N1 a to 23%, which is not enough either.
- N1 c also keeps the flicker 20 BPM away from the label, as b does. A quarter of N5 is dark skin. The plan does not
  say so.
- One comparison with PyTorch ran beside Node and took 465 MB for about a second. It now runs alone with 249 MB. All
  final runs stayed under 300 MB.
- As the plan says, one row of public metadata of a person below rank 65 was displayed by accident. It was not used.

## Limits

The light is simulated, on simulated and on real faces. No screen or lamp was filmed, and nobody has measured how
often such light occurs. Strength in N1 is half the swing of the strongest channel, 0.3% to 3%, my estimate for a
screen. Rates are per window, and the app asks once per second, so a session shows more than a window does. The six
people come from one dataset and one camera. That the weights came from the committed script is supported by the
training log and the push times, not proven.

## Reproduce

```sh
python -m unittest experiments.browser_v1.test_browser_v1_audit          # 21 tests, about a minute
python experiments/browser_v1/test_browser_v1_audit.py study N1 A3 A4    # rows of the plan, all without names
python experiments/browser_v1/test_browser_v1_audit.py torch             # with an interpreter that has PyTorch
BROWSER_V1_RUNTIME=model_runtime.mjs python -m unittest …                 # the same tests on another runtime file
```

Needs NumPy, Node, the staged `weights.bin` and, for the rows on people, the cached windows. L2 also needs the public
file index of the dataset, saved as `mcd-index.json` in the scratch folder. Nine tests describe the defects above.
They expect each defect at the reviewed versions and become ordinary tests once the file changes. On a scratch copy
with conditions 2 to 4, 6 and 7 applied, every test passes, and the two that need new weights still expect the light
failure.
