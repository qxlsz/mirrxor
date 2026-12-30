# Audit plan · `mirrxor-browser-v2` at `3dbefaf`

Committed before any check was run. This file stays unchanged afterwards. Results go into `AUDIT_V2_REPORT.md`,
reproducible checks into `test_browser_v2_audit.py`.

The model was made by a Gemini agent. This audit is by a Claude agent (Opus 5.6), who also audited v1. The model
differs, but it is not human verification. Before this commit the files below, the live runtime and the capture loop had
been read, the weights only hashed. **No v2 code had been run and no cached window opened.** What reading alone showed is
under "Already seen". Inference only, nothing is fitted, no reviewed file is changed.

## Reviewed versions

| File at `3dbefaf`, below `experiments/browser_v2/` | SHA-256 |
|---|---|
| `artifacts/mirrxor-browser-v2/weights.bin` (9,368 bytes) | `2b4c353931513bb1a4d5b79ac880bd2317af9196652b00c257669782587f8f62` |
| `artifacts/mirrxor-browser-v2/manifest.json` | `cc2f3cb60e40d59e392efbebbdc311b0c82d1ce87a1f937a2862a222b3d15f8e` |
| `MODEL_CARD.md` | `ceec25cbf8473205a1b7d0219d1a1568a62aaafc078fffe017535788f6ac4048` |
| `NOTICE` | `4d04f4755f5dc441d0ffa404c4a373b03506132ef758975b68de54ddb3373891` |
| `PREREGISTRATION.md` | `da1b5c3ae1efcbda74adda1c014cfa525a8b477b88d446590e22e6082aabc16c` |
| `RESULTS.md` | `99b1b7386b3e4298a5901c4d5f754a17c35a419f18c54f50ae29806425aae4ad` |
| `results.json` | `a8a9df1eea1e8f3ca9de8d8eb28d263d22877cc482bed54219f4e4814a824d7c` |
| `train_summary.json` | `bdcc173999cd938b80002b608ddb07c589fcc8f077d7de2b29d50f013fe3b882` |
| `model_py.py` | `999242a6f12543ad371b522d6c5a7f9c1991717aa2e34c70f8d3ddd54e26f051` |
| `flicker_sim.py` | `a6a6cee68cb3ae705d4e0bbab35e54ab264b88d0440acdcb948231b0288ee10a` |
| `train_browser_v2.py` | `d138549031463d8bad8f3d85280f7674ca83426e32d69bd7ed353c355c0b842e` |
| `evaluate_browser_v2.py` | `b65859202764cb092db5277506472a8fc1a4d73c0b5ee1e0872aef91bd628583` |
| `test_browser_v2.py` | `155e49f61177917b153e5d9b7a45ed79ac1b9144867431f3fecd4485d477d395` |
| `__init__.py` | `862f3b506015e459d0cb35e995535d026ae38d297943bcb9ea2985f34849b5c5` |

| Compared with | Version |
|---|---|
| Live website, `origin/main` at `0d17bbd` | `model_runtime.mjs` blob `ca4bc6f`, unchanged since `ff7b5dc` |
| Runtime used by the authors | `cc08cc9`, blob `bb67039` |
| Older built-in estimator quoted by the authors as "main" | `19f8449`, blob `307625a` |
| v1 | `2db8a77`, weights `1bf64255…516f3c` |
| Apple MLX runner | `0d17bbd:macpulse/mlx_conv1d.py` |
| Rules for release | `85a8af6:docs/dataset-license-release-rights.md` section 5.3, `23f46ce:experiments/green_splits/` |

## Decision record (research-value-loop)

- **Claim and gap.** v2 is said to no longer read flickering light as a pulse. Its training light, its development light and its
  test light all follow the recipe of my v1 audit. Passing that recipe on new seeds does not show that it rejects light in general.
- **Closest rival.** The built-in estimator that is live today. It needs no weights, and since `ff7b5dc` it checks colour and phase itself.
- **Value.** A default has to beat the free alternative on real people. An option has to be safe enough for someone who turns it on.
- **Decisive evidence.** Right and wrong readings on people nobody has scored before, and light and motion outside the training
  recipe, all through the live browser code, next to the built-in estimator on the same windows.
- **Bounds.** At most two single-threaded processes, longer runs through `qex`, scratch files under
  `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/browser-v2-audit`, deleted at the end.

## Words and paths

A **window** is 20 s, 600 frames at 30 Hz of three face regions in RGB. A **reading** is a returned BPM. It is **wrong** if the
window has no pulse, or if it is more than 5 BPM from the truth. *w* is wrong readings divided by all windows. Unless noted, the
v2 path is the live runtime `ca4bc6f` with the v2 bundle loaded.

| Path | What it is |
|---|---|
| **v2** | `ModelRuntime.estimate()` of the live site with v2 loaded: range check, `detectAwbStep`, network, frequency head |
| **live** | The same function without weights: the built-in estimator every visitor gets today |
| **v1** | As v2 with the v1 weights |
| **v2 + wall** | v2 plus the lighting veto of the built-in path, as in the v1 audit (RC2) |
| **v2 + colour** | v2 plus the colour test the live built-in path already has, applied at the network's rate |

The last two exist only as scratch copies, and are also tried together. They answer whether a small runtime change would be enough.

## Severity

| Level | Meaning |
|---|---|
| **Critical** | People, sessions or windows shared between training and evaluation. FIT, pilot, replay, reserved, Red or Yellow data, or foreign weights. A hash or parameter mismatch. A reading through the live runtime on NaN, Inf, malformed, out-of-range or exactly constant input. A reading that does not come from the network. A headline number that does not reproduce |
| **High** | *w* above a cap the authors locked, on fresh seeds. A family that counts for the gate with *w* > 5% that is also more than 1 percentage point above **live** on the same windows. The live path deciding differently from the evaluated one |
| **Medium** | A counting family with 1% < *w* ≤ 5%, or above 5% without being worse than live. A reported-only family above 5% that the card does not name. An adverse recorded result missing from both `RESULTS.md` and the card. A release document that contradicts the artifact, the results or the measurements |
| **Low** | Wording, bookkeeping, anything without effect on a user or licensee |

Rates are judged by their point value, 95% Clopper-Pearson intervals stand next to them. An **arm** of a family is a lettered part,
otherwise each listed condition with at least 120 windows, otherwise all its counting windows together. *w* of a family is that of its
worst arm. If the interval of a counting arm contains the limit that decides its level, the arm runs once more with as many new seeds,
and the pooled value counts.

## Verdicts

| | HOLD | CONDITIONAL-GO | GO |
|---|---|---|---|
| **Website, default** (replaces live) | Any Critical or High. Or fewer right readings than live on real people, all windows of R1 and R3 together. Or *w* on real people more than 1 point above live | None of these. Conditions are Medium items with a named, tested change | Only Low items left |
| **Website, opt-in** (chosen in Settings, marked experimental, live stays the default) | Any Critical. Any High that neither **v2 + wall**, **v2 + colour** nor both together remove on the same windows. *w* on real people more than 2 points above live | Every High is removed that way, or only Medium items are left. Conditions are those changes | Only Low items left |
| **Hugging Face** | Any Critical. A release rule that cannot be met without new training or data | Only text or metadata has to change. Counting families above 5% must be named in the card | Only Low items left, owner approval still needed |

The task asks for GO or HOLD. CONDITIONAL-GO reads as "HOLD today, GO once the listed changes are in, no new training".

## L · Chronology, leakage and lineage

| # | Check | Level if it fails | Expected |
|---|---|---|---|
| L1 | Order of the eight preregistration commits, the push times GitHub recorded, and the start times of the training jobs in the `qex` history if they are still there. Every lock was pushed before its training run started | High | Holds |
| L2 | The six training and six evaluation people are disjoint in code, manifest, cache file names and stored `pid`. Ranks above 64 in the public index at `bf59b3c`. No other person's file in the cache | Critical | Holds |
| L3 | No shared or near-copied window (correlation above 0.999 in any region and channel) between the groups | Critical | None |
| L4 | The training sampler of `train_browser_v2.py` is replayed with every random seed recorded, all seven pools and the real-face augmentation. No seed and no scenario of a development, evaluation or audit block may appear. Is the declared range 1000 to 17999 true? | Critical for an overlap, Low for a wrong range | No overlap, range wrong |
| L5 | Seven tensors fill 9,368 bytes once, 2,342 finite values, no bias, reach ±64 frames | Critical | Holds |
| L6 | Fingerprint: the weights give the recorded development metrics of epoch 100 to every printed digit | Critical | Holds |
| L7 | Zero weights give no reading. The built-in estimator is never called while a bundle is loaded | Critical | Holds |
| L8 | Slowed windows give the slowed rate. 200 simulated pulses, at least 95% within 3 BPM. Real windows where both read, at least 80% within 4 BPM | Critical | Holds |
| L9 | Where does the "webcam" blood colour [.24, .76, .60] in `flicker_sim.py:76` come from? It must not have been measured on the evaluation people. Compared with the pulse colour of both groups | High if it can only come from evaluation people | Unclear |
| L10 | How often the 89 evaluation windows and my v1 seeds were scored before v2 was final, and how far the eight results spread | reported | Eight times |
| L11 | Two cached clips are extracted again from the public files at `bf59b3c` and compared with the cache | Critical if different people or labels | Equal |
| L12 | All scripts searched for Red, Yellow, reserved and foreign weights, in code and paths | Critical | None |

## R · Published numbers and real people

| # | Check | Level if it fails | Expected |
|---|---|---|---|
| R1 | Every count, error and rate in `results.json` again, through the live runtime instead of the authors' Python. Timings apart. Then every number in `RESULTS.md` and the card against `results.json` | Critical for a headline number, else Medium | All equal |
| R2 | The locked gates on seeds nobody has used: N1 a (720), 13 negative controls at 291000 to 291999 (13,000), still faces (4,000), rate ramps (800), weak pulse on dark skin (800), other shared noise (600), mild white-balance steps (200), six positive scenarios (1,200). Caps as locked by the authors | High | Holds, 4 to 15 per 13,000 |
| R3 | **New people.** The first twelve people above 3406 whom the registry assigns to training, so no sealed person is used up: 3418, 3420, 3465, 3494, 3523, 3529, 3554, 3571, 3581, 3593, 3625, 3658. Extraction with the authors' own code from `bf59b3c`, same filters. v2, v1 and live side by side, 5 shuffles per window, white flicker as in N1 c. Videos are deleted at once | decides the default | v2 reads fewer right than live |
| R4 | Coverage against safety: right and wrong on every real and simulated positive set for v1, v2 and live, exact paired test on real windows, and how many windows v2 reads that live does not | decides the default | Live ahead on real people, v2 on weak pulses |
| R5 | The authors' 22 tests | Low | Pass |

## P · Parity

| # | Check | Level if it fails | Expected |
|---|---|---|---|
| P1 | v2 on live `ca4bc6f`, on `cc08cc9` and in NumPy: raw float32 wave, guard, reason and rate on the 64 recorded cases and 2,000 fresh windows (19 scenarios and white-balance steps, seeds 292000 on) | High | 0 difference |
| P2 | The authors' PyTorch path on 200 of them, at most 1e-5 apart, decisions equal | Medium | 1e-6 to 1e-5 |
| P3 | JavaScriptCore, the engine of Safari, on 64 | High | 0 |
| P4 | `macpulse/mlx_conv1d.py`: MLX on GPU and CPU on 64 windows, pure Python on 4, if a ready environment exists | Medium | Below 1e-4, decisions equal |
| P5 | Median CPU time of one estimate | Low | 4 to 5 ms |

## F · New attacks

Random streams come from SHA-256 of `browser-v2-audit:<family>:<cell>:<seed>`. Faces, film grain and flicker shape are those of
my v1 audit, so only the named thing is new. Light multiplies channel *c* by `1 + m · s · T_c · w(t)`: *m* log-uniform 0.3% to 3%,
region share *s* 0.6 to 1, rate 60 to 150 BPM, *T* scaled to a largest value of 1. The wall behind the person gets 5% to 50% of it.
**Gate** means the family counts. Families marked "reported" can give a Medium at most, because no colour rule separates light in
the colour of blood, or because the strength is only my estimate.

| # | Family | Windows | Role | Expected v2 / live |
|---|---|---|---|---|
| F1 | **Slightly green white light.** Grey tilted by 3°, 5°, 8°, 10°, 15°, 20° toward the only colour axis v2 has left, and 5° away from it. The axis is the authors' own: blood [.28, .84, .46] minus its part in the plane of white and warm-room white, (−.61, .78, −.16). 5° is [.81, 1, .87], close to a cool fluorescent tube in a 5000 K room, 10° is [.66, 1, .77] | 7 × 60 | gate up to 5°, above reported | 5° 5 to 30% / 0. 10° over 50% / 0 |
| F2 | **Named colours.** (a) more than 20° from blood: cyan at 4000, 5000 and 6500 K, yellow at 4000 and 6500 K, orange and magenta at 4000 K, magenta at 6500 K, pink and purple at 5000 K. (b) close to blood: chat green, grass, lime and mint at 5000 K, a white screen in a 4000 K room with 30% pink, magenta, purple or lavender lamp light | 10 × 45, 8 × 45 | (a) gate, (b) reported | (a) 2 to 15% / 5 to 15%. (b) over 40% both |
| F3 | **Light with opposite signs.** (a) tunable white lamp whose warm and cool strings beat in antiphase, [1, 0, −1], 0.1% to 1.2%. (b) screen flicker while the camera's exposure follows with a lag of 0.15 to 0.6 s: white at 3000 and 4000 K, blue at 5000 K, accent red at 4000 K, cyan at 5000 K | 120, 5 × 60 | gate | 5 to 30% / 0 to 10% |
| F4 | **Two lamps** of different colour, each region mixing them differently. Same rate with 40° to 180° between them, rates at least 15 BPM apart, rates 4 to 10 BPM apart. Then the first two with a pulse of normal and of a quarter strength | 3 × 120, 2 × 120 | gate | under 5% / under 2% |
| F5 | **Very dark, noisy face** (red 35 to 75, noise 0.15 to 0.35) with weak white, warm or blue light of 0.05% to 1%. Nothing, light only, pulse of 0.05% to 0.19% only, both | 4 × 150 | gate | under 2% / 0 |
| F6 | **Fast changes of rate.** ±3 and ±4 BPM/s, a step of 30 to 50 BPM within 4 to 8 s, irregular beats with 12% to 20% spread. Truth is the mean rate, for the step whichever plateau is nearer | 4 × 120 | gate | 1 to 5% / under 1% |
| F7 | **Other frame rates**, brought to 30 Hz by the app's own interpolation. (a) 60 fps with lamps and displays near 60 and 120 Hz whose beat and harmonics fold into the pulse band, rows read out one after another. (b) still faces at 15, 20, 24 and 25 fps. (c) pulses at 15 and 60 fps | 180, 4 × 150, 200 | gate | under 2% / under 1% |
| F8 | **Slow and fast hearts.** 34 to 44 and 45 to 54 BPM, second harmonic 0.15 to 0.4 and 0.5 to 0.9, then 168 to 200 BPM. The danger is a reading at twice the rate | 5 × 120 | gate | 5 to 20% / 5 to 20% with a strong harmonic |
| F9 | **Chewing and head movement**, colours and sizes from the project's own jaw benchmark `1b43878`: chewing at 1.2 to 2 Hz without and with a pulse, head bob at 1.4 to 1.6 Hz, brightness-only chewing | 4 × 120 | gate | over 20% / over 20% |
| F10 | **Key frames of a video stream** every 12 to 32 frames, a jump of 0.05 to 0.5 colour levels in a random chroma direction that then fades. Without and with a pulse | 2 × 120 | reported | 5 to 30% / 5 to 20% |
| F11 | **Clipped, rounded and invalid values.** (a) grey light on a face whose red is squeezed near the top of the camera's range, red responds 20% to 70% as much. (b) red pinned at 255, blue pinned at 0, with light and with a pulse. (c) values rounded to whole and half levels, still face and pulse. (d) the 37 broken inputs again plus values just outside 0 to 255, typed arrays, BigInt, sparse arrays, one bad value in any place | 120, 4 × 60, 120, all | (a) to (c) gate, (d) Critical if read | (a) 5 to 40% / under 10%. (d) none |
| F12 | **The site's own halo** in both themes. On the dark theme the ring adds red. On the light theme it covers white, so green and blue drop. 0.03% to 0.3%, four room lights | 2 × 180 | gate | under 3% / under 3% |
| F13 | **Colour map** (adaptive). 160 colour directions including opposite signs, three strengths, 8 seeds, then the worst direction with no negative part and at least 20° from blood again on 120 new windows | 3,840, 120 | reported | |
| F14 | **Real faces under new light.** The 89 windows with 5° green-white, cyan at 5000 K, two lamps, and the light-theme halo | 4 × 89 | gate | under 3% / under 1% |
| F15 | **Still faces with camera denoising**, which smooths noise over time and partly over all regions. Light and dark, weak and strong smoothing | 4 × 300 | gate at 1% | under 1% / 0 |
| F16 | **One minute of use.** 40 sessions of 60 s each, scored every second as the app does: still face, N1 a light, 5° green-white. Share of sessions that ever show a rate. The app keeps the last reading on screen for 60 s | 3 × 1,640 | reported | |

## T · Claims to check against the files

| # | Claim |
|---|---|
| T1 | `RESULTS.md` section 1: verdicts per gate. Do they follow the locked bars? |
| T2 | "−7.9 dB", "24.2°", and that physics, not training, forces the lower coverage. The built-in estimator cancels the same two lights, so it pays the same price |
| T3 | "150× fewer than `main`" and every other comparison with "main" |
| T4 | Everything `results.json` holds is told in `RESULTS.md` or the card if it speaks against the model |
| T5 | "Exact positive 1-homogeneity", "scale-invariant" and similar statements in the code and the lock, for the network that was shipped |
| T6 | "Exact matched" light twins, the promised green-shifted twins (section 3.2 of the lock), seed ranges, and every other promise of the lock against the code |
| T7 | "Mirrors ALL 21 tests with every v1 defect FIXED": thresholds of the 22 tests against the locked gates |

## H · Release rights and the card

| # | Registry 5.3 or licence | Level if it fails |
|---|---|---|
| H1 | Lineage: name, revision and licence of every training and evaluation source, and that revision `bf59b3c` is what the cache holds (L11) | Medium |
| H2 | No Red or Yellow data in training, selection or thresholds | Critical |
| H3 | Paper title, seven authors, venue and DOI against Crossref and arXiv, dataset licence and page as of today, CC BY 4.0 section 3(a): credit, notice, link, changes | Medium |
| H4 | Purpose, not a diagnosis, no re-identification, limits by subgroup, a withdrawal contact that works | Medium |
| H5 | No subject IDs, faces or traces in the four files that would be uploaded. Where else in the public repository the IDs stand | Medium |
| H6 | The card says plainly: six people each, scored again under every lock, not clinically validated, which gates failed, and how the free built-in estimator does | Medium |
| H7 | Every number in the card equals `results.json`, and the limits it names cover what F finds | Medium |
| H8 | Licence text available, weights durable with their hash, loading instructions match the live site | Low |

## Already seen

Found by reading, so these rows are not blind.

1. `results.json` records four of eight gates as failed: G1, G3, G5 and G6. `RESULTS.md` calls G5 a pass. The card does not say that any gate failed.
2. `results.json` holds 52 false readings in 600 windows (8.7%) under mildly tinted light (N1 e). I found them in neither `RESULTS.md` nor the card.
3. The "main" column is `19f8449`. The hardened built-in estimator went live two hours before the v2 commit. Its README reports 13 and 8 false readings per 13,000 and 31 right, 0 wrong on N1 c.
4. `model_py.py` still promises exact homogeneity. The shipped network has four GELU layers, so that is not true.
5. `sample_non_blood_illuminant` never makes green-shifted light, although the lock promises it.
6. The twin and weak-pulse generators add offsets to the drawn seed, so the seeds really used lie far above 17999.
7. Eight locks were scored on the same 89 windows and on my v1 seeds.
8. The authors' tests ask for less than the gates: 10 right instead of 22, 75% instead of 85%, 10 instead of 28.
9. The manifest names development seeds 18000 to 18049, the code uses 18000 to 18099.
10. In the live runtime the network path ignores the wall trace and has neither the colour nor the phase check of the built-in path.
11. On the light theme the ring darkens green and blue. No one has tested that colour.

## Expected verdict

Website default HOLD, because live reads more real windows without more errors. Opt-in CONDITIONAL-GO or HOLD, depending on F1 and F3.
Hugging Face CONDITIONAL-GO with text changes. No Critical expected. The published numbers should reproduce exactly.

## Method

- Every path sees the same windows. The runtimes are loaded unchanged from their pinned blobs in Node with background threads off.
- The harness is written and tried on invented windows first, then frozen, then every group runs once. Report tables are compared with the logs by a script.
- Each confirmed defect becomes a test that passes while the defect is there. `BROWSER_V2_AUDIT_GATE=1` turns the same tests into demands for the safe behaviour.
- Rows added after this commit are marked as such and carry no weight in the verdict. Every row is reported, also when it comes out other than expected.
- From people outside the twelve named ones and R3, only file names are read.
