# Audit report · `mirrxor-browser-v2` at `3dbefaf`

**Website: HOLD, as the default and as an option in Settings.**
**Hugging Face: HOLD today. GO, with the owner's approval, once the text changes below are in. No new training needed.**

The numbers are real. All 468 recorded values reproduce exactly through the live site's own code. The fault that stopped v1
is gone: under weak white or blue light v2 gave 1 reading in 2,160 windows without a pulse, v1 gave 1,592. But v2 did not
learn the colour of blood. It learned "greener than white". Cyan light, yellow-green light, tunable white lamps and the
site's own light theme still look like a pulse to it, and it shows slow hearts at twice their rate. On real people it is
not better than what visitors already have.

| Channel | Verdict | Why | What changes it |
|---|---|---|---|
| Website, default | **HOLD** | 14 tested situations rated High: more than 5% wrong readings, and clearly more than the live estimator. On real faces 33 right and 3 wrong, the live estimator 48 and 0 | Conditions 1 to 3, and then as a second voice beside the live estimator, not instead of it |
| Website, option in Settings | **HOLD** | The plan allowed two small repairs, the wall and colour checks the live estimator already has. Five of the 14 survive both: slow hearts (three), irregular beats, and the beating ring on the light theme | Conditions 1 to 3. A larger repair without training was tried and passes all model tests of the gate |
| Hugging Face | **HOLD today**, text changes only | The card does not name most of what fails, that four of eight gates failed, or how the estimator without weights does | Condition 4, then the owner decides |

By the letter of the plan one more row would block Hugging Face. One training window equals one of the 160 light windows
that helped to pick the training epoch (seed 2018034), and row L4 calls any such overlap Critical. I drew that row too wide.
The released weights refuse that window, and no evaluation window is touched. I advise to treat it as Low. I report it
instead of loosening the rule in silence, and the owner may see it differently.

Plan and rules were locked in [`AUDIT_V2_PLAN.md`](AUDIT_V2_PLAN.md) (`8fafb4b`), the harness was frozen in `56b80b5`, both
before v2 ran for the first time. Inference only, nothing was fitted. The auditor is a Claude agent, the author was a Gemini
agent. This is not human verification.

**Words.** *Live* is the built-in estimator every visitor gets today, `model_runtime.mjs` blob `ca4bc6f`, unchanged since
`ff7b5dc`. A window is 20 s. A reading is wrong if there is no pulse, or if it is more than 5 BPM off. An arm is one tested situation.

## Coverage against safety

Real faces from MCD-rPPG, right / wrong readings. The twelve new people were drawn by a rule fixed in the plan. No other branch of the repository names them.

| Windows | n | v1 | v2 | live | live, and v2 with four checks where live is silent |
|---|---:|---:|---:|---:|---:|
| Six known people | 89 | 22 / 1 | 10 / 1 | 11 / 0 | 16 / 0 |
| Twelve new people | 182 | 15 / 2 | 5 / 0 | 2 / 0 | 5 / 0 |
| Known people under white light (N1 c) | 267 | 5 / 29 | 11 / 0 | 31 / 0 | 38 / 0 |
| New people under white light | 546 | 4 / 58 | 7 / 2 | 4 / 0 | 8 / 0 |
| **All** | **1,084** | **46 / 90** | **33 / 3** | **48 / 0** | **67 / 0** |

- **Zero wrong is not what v2 adds.** Live has none in 1,084 windows, v2 has three. Without extra light the two are level, 15
  right against 13 in 271 windows (exact paired p = 0.81). Under white light live is ahead, 35 to 18.
- **The known people flatter everyone.** v2 reads 12.4% of their windows and 2.7% of the new people's (p = 0.004), live 12.4%
  and 1.1%. Ten of the twelve new people never got a reading from v2, eleven never from live.
- **What v2 does add is weak signals, so far only in simulation.** A weak pulse on dark skin: 164 of 200 right on fresh seeds, live 14.
  Six normal scenarios: 1,165 of 1,200, live 777. The difference is mostly strong slow drift.
- **The two read different windows.** Of the 23 plain windows either reads correctly, only 5 are shared. Letting v2 speak only where live is
  silent, behind the four checks below, gave 67 right and none wrong. This is the most useful role I see for v2. It was found
  after the lock and has to be confirmed on new people.

The older probes, wrong readings unless noted:

| Probe | Windows | v1 | v2 | live |
|---|---:|---:|---:|---:|
| White or blue light, no pulse: recorded / authors' unseen / my fresh seeds | 720 each | 542 / 530 / 520 | 0 / 1 / 0 | 0 / 0 / 0 |
| Pulse at 1, ½, ¼ strength with that light, right / wrong | 360 each | 216/2, 162/52, 80/141 | 306/0, 270/0, 161/0 | 357/0, 342/0, 176/0 |
| Negative controls at 91000 / 125000 / fresh 291000 | 13,000 each | 13 / 15 / 13 | 4 / 8 / 4 | 13 / 12 / 6 |
| Red accent light / green light | 180 each | 64 / 145 | 0 / 57 | 0 / 28 |
| Mildly tinted light (N1 e) | 600 | 314 | **52** | 7 |
| Still faces, recorded / fresh | 4,000 each | 35 / 44 | 2 / 1 | 0 / 0 |
| Rate ramps, recorded / fresh | 800 each | 6 / 4 | 4 / 4 | 0 / 0 |

## What fails

Wrong readings in percent of the windows of each arm. "High" means above 5% and more than one point above live on the same windows.
Arms with * were run on a second block of seeds, as the plan asks near a limit.

| What is in the window | n | v1 | v2 | live | v2 with four checks |
|---|---:|---:|---:|---:|---:|
| Heart at 45 to 54 BPM, strong second harmonic | 120 | 77.5 | **29.2** | 0 | 0 |
| Heart at 34 to 44 BPM, strong second harmonic | 120 | 75.8 | **20** | 0 | 1.7 |
| Heart at 34 to 44 BPM, normal second harmonic * | 240 | 29.6 | **7.1** | 0 | 0 |
| Irregular beats * | 240 | 12.5 | **5.4** | 0.4 | 0 |
| The site's own ring, light theme | 180 | 58.3 | **36.1** | 5 | 15.6, and none once the ring stands still |
| Tunable white lamp, warm and cool in turn | 120 | 73.3 | **40** | 0 | 0 |
| Red squeezed near the top of the camera's range | 120 | 70 | **38.3** | 5.8 | 4.2 |
| Coloured light more than 20° from blood | 450 | 51.8 | **28** | 4.2 | 3.8 |
| One channel pinned at 255 or 0 | 240 | 31.3 | **27.1** | 12.9 | 8.3 |
| Two lamps, same rate / two rates / close rates * | 120, 120, 240 | 44, 38, 42 | **22.5, 10, 9.6** | 0, 0, 0 | 0.8, 0, 0 |
| Two lamps over a quarter-strength pulse * | 240 | 27.9 | **6.3** | 0 | 0 |
| Screen flicker while the camera's exposure follows | 300 | 65.7 | **12.7** | 0 | 0.3 |

Medium: slightly green white light up to 5° (1.7*), 45 to 54 BPM with a normal harmonic (4.2*), the ring on the dark theme (1.9*), two lamps
over a normal pulse (1.3*), real faces under new light (4.9*, 35 wrong in 712, of which 30 under cyan, live none).

**Colour.** v2 refuses light that is redder or bluer than white and reads most light that is greener, up to 34° from blood.
Cyan was read in 64% of windows, yellow in 44%, orange, magenta, pink and purple in none. White flicker in a room with a pink or purple lamp
looks green to the camera and was read in 56% (reported only, live 7%). The worst real colour in a map of 160, a yellow-green, was read in 67% of 120 new windows,
by live in none. The card calls green light a "physical edge case". For colours this far from blood it is a gap in training: only 2% of the
training light lies more than 8° on the green side of white, and the green-shifted light the lock promises was never drawn. A second light model, in which lights add up first
and the camera's curve comes last, agrees: white and blue 0 of 240, cyan 63%, yellow 56%, tunable lamp 72%.

**The ring.** On the light theme the red ring covers white, so the page loses green and blue light. I rendered the live page in Chrome at fixed points
of one beat, camera on. Green drops by 0.35% in a laptop window and by 1.04% in a window 500 pixels wide. With exactly that light v2 reads 0% of windows in a lit
and 16% in a dark room on the laptop, 17% and 93% in the narrow window. Live reads 0, 0, 0 and 31%. The ring beats at the displayed rate, so a wrong rate can keep itself alive.

**Slow hearts.** 55 BPM is the lowest rate the site shows. A heart at 40 should give no reading, v2 shows 80. Of 184 wrong readings, 183 are at twice the rate. A normal second
harmonic is 0.15 to 0.4 of the first, a strong one 0.5 to 0.9. With the sharper wave of a finger sensor, in between at 0.4 to 0.6, it is 47% at 34 to 44 BPM and 38% at 45 to 54. On real faces played slower it is rare: 11 wrong readings in
1,083 windows, two of them at twice the rate, live none.

**How much rests on my wall.** Live looks at the wall behind the person, v2 does not. In the locked families the wall got 5% to 50% of the
light. With none on it, live reads all 180 green-screen windows (v2 71), 74% with squeezed red (v2 38%) and 18% instead of 4% of the coloured light. Squeezed red is then
no longer High. The other thirteen arms stay High.

**`main` moved** to `afc40a3` while I was testing. The estimator file is the same. New in front of it is a check that drops a reading, also from a loaded
model, when the wall shows a line at that rate. With the wall in full view it stops a cyan lamp in the room (79 to 8 of 120), but not a cyan screen (72 to 71),
the ring (112 to 112) or slow hearts (41 to 41).

## A repair that was tried

It needs no training. `test_browser_v2_audit.py repair <folder>` writes both files.

1. **Page.** While the camera runs nothing beats (`.streaming .halo i, .streaming .stage, .streaming #cam, .streaming .kicker i, .streaming .plot::after { animation: none; }`).
   The rendered page then gives the same light over the whole beat.
2. **Runtime.** A reading of the network only counts if (a) the wall does not show that rate, (b) it passes the colour test, both cut
   word for word from the live built-in path, (c) the untrained POS wave has its strongest line within 5 BPM of it, and (d) both halves of the network's
   own wave have theirs within 6 BPM.

With both, all model tests of the gate pass, every High arm drops out, and the time per estimate rises from 4.4 to 6.0 ms. The price: 29 instead of
33 right on real faces, 402 instead of 422 of 800 on weak dark skin, 361 instead of 569 on rate ramps. All of this was added after the lock, on windows I had already seen.
It still reads 33% of the yellow and 13% of the cyan windows of the second light model, live 31% and 33%.

## Conditions, in order

| # | Change | Needed for | State |
|---|---|---|---|
| 1 | Nothing on the page may beat while the camera measures. The live estimator needs this too | website | tried |
| 2 | The four checks in front of the network | website | tried |
| 3 | One locked run of both on new seeds, new lights and new people, with the role written down first: v2 speaks where live is silent. `BROWSER_V2_AUDIT_GATE=1` is the starting gate. The 74 people the registry seals beyond the known six are untouched | website | open |
| 4 | The text below in the card. 52/600 and the first scoring under lock 1 in `RESULTS.md`, and the live estimator instead of `19f8449`. Development seeds in the manifest, the false sentence in `model_py.py`, a licence file | Hugging Face | open |
| 5 | For a v3: light in every colour greener than white and with opposite signs, slow and irregular hearts labelled "no reading", the promised rate ramps, seeds without offsets, a final check on people not scored during development | any wider role | open |

## Release rights and the card

Checked against section 5.3 of the registry, CC BY 4.0 section 3(a), Crossref, arXiv and the dataset page, all as of 2026-12-29.

| # | Result | Finding |
|---|---|---|
| H1 Lineage | holds | Name, revision, licence and evaluation source are there. Two clips extracted again from `bf59b3c` equal the cache bit for bit. Low: `extract_mcd_green.py:31` still downloads from `main`, which is `bf59b3c` today |
| H2 No Red or Yellow data | holds | None in code or paths |
| H3 Attribution | holds | Title, all seven authors, venue, DOI and arXiv number are right, licence link and changes are given. Low: the ban on commercial use without validation is advice of the dataset page, not of its licence |
| H4 Disclosures | holds | Purpose, no diagnosis, no identification, no skin tone in the data, collected mainly in Russia, working contact |
| H5 No subject IDs | holds | None in the card, notice, manifest or weights. Low: in the public repository the lock, three scripts and `results.json` name them, the last with accuracy per person, and so do the plans and tests of both audits. They are the dataset's own file names. Upload only the four files |
| H6 Plain limits | **Medium** | "Early research prototype", "not clinically validated", six people and repeated scoring are there. Missing: gates G1, G3, G5 and G6 are recorded as failed, and an estimator without weights ships beside it and does as well on real faces |
| H7 Numbers and limits | **Medium** | All numbers equal `results.json`. The limits name narrow green light only. Low: "3.84 ms unloaded" is the network with random weights. I measured 4.4 ms |
| H8 Licence text, storage | Low | No licence file in the repository. Weights are committed with their hash. The panel is called "MirrXor model", and the site's content policy blocks loading from Hugging Face directly |

Suggested text for the card:

> **Known failures.** This model reads most light that is greener than white as a pulse, not only green light: in simulated windows without a pulse, 64%
> under cyan light, 44% under yellow light, 40% under a lamp that alternates between warm and cool white, 56% under white flicker in a room with a
> pink or purple lamp. The lowest rate it reports is 55 BPM, and it can show a slower heart at twice its rate (4% to 29% of simulated windows). With irregular beats about one
> window in 20 was off by more than 5 BPM. Do not use it near a changing light source.
> **Coverage.** On twelve new people it read 5 of 182 windows, all correctly. The built-in estimator without weights read 2. On the six
> people used during development it read 11 of 89. Those six were scored nine times while the model was developed. Four of eight preregistered gates failed (G1, G3, G5, G6).

## Claims in the files

| # | Finding | Level |
|---|---|---|
| T1 | `RESULTS.md` is open about G1, G3 and G6, but calls G5 a pass although `results.json` records a fail (5.04 ms against 5.0). The machine was busy, I measured 4.45 ms, so the gate is met in substance | Low |
| T2 | "−7.9 dB" is right for 23.9°, not for the printed 24.2°. That physics forces the low coverage is not shown: the untrained estimator cancels the same two lights and reads as many real windows | Medium |
| T3 | "150× fewer than `main`" compares with `19f8449`. Against the estimator that was live when v2 was committed it is 16 to 31 in 39,000 windows, about half. "22.7× above `main`" on weak dark skin still holds | Medium |
| T4 | Two adverse results are missing: 52 of 600 (8.7%) under mildly tinted light, and a first scoring under lock 1, see below | Medium |
| T5 | `model_py.py:7` promises exact homogeneity. Doubling the input changes the scaled output by 48% of its peak. The same sentence in the lock was true for lock 1 only | Low |
| T6 | Promised and not done: green-shifted light, and ramps of 0.5 to 1.5 BPM/s. Training rates change by at most 1.8 BPM over the whole 20 s | Medium |
| T7 | The authors' 22 tests pass, but ask for less than the gates: 10 right instead of 22, 75% instead of 85%, 10 instead of 28. They do not show that the gates are met | Low |

**Lock 1 was trained three times.** The job history of the shared queue still has every run. Each lock was pushed before its training, and the released hash was
exported by job `5e20f0cc`, which started 5.5 minutes after lock 8 was pushed. But under lock 1 the script was changed twice without an amendment, the second time after a full scoring on
the six people (job `e2ec0f3b`: 1 reading, 66 of 200 on weak dark skin). The "Full Preregistered Lock Progression" lists only the second
scoring. So the six were scored nine times. The nine results range from 1 to 19 readings, and the last lock was not the best on real faces. It was fixed in advance and reported as it came out, which is to the authors' credit.

## What holds

| Row | Result |
|---|---|
| R1 | All 468 recorded counts, errors and intervals equal, through the live runtime |
| R2 | The locked gates on fresh seeds: 0/720, 4/13,000, 0/5,000 on shared noise, 1/4,000 still faces, 4/800 ramps, 0/200 dark faces without a pulse, 0/600 on other noise, 0/200 on mild white-balance steps |
| L1 to L3 | Locks before training, people disjoint, ranks 144 and above, no copied window in 40,588 pairs (highest correlation 0.995, from slow drift) |
| L4 | No evaluation or audit window in training. One development window shared, see above. The seeds really used run from 153,990 to 34 million, not 1000 to 17999 (Low) |
| L5 to L8 | 2,342 values fill the file, reach ±64 frames. They give the recorded development metrics to every digit. Zero weights give no reading, the fallback is never called. Slowed windows give the slowed rate in all 400 simulated and 24 of 25 real pairs |
| L9 | The "webcam" blood colour in the simulator is 2.1° from the training people and 3.0° from the evaluation people. No sign that it was measured on the latter |
| P1 to P5 | Live file, `cc08cc9` and NumPy agree bit for bit on 2,064 windows, Safari's engine on 64. PyTorch differs by at most 6.4e-6, Apple's GPU by 6.3e-6, its CPU by 5.1e-6, pure Python by 1.3e-6, all decisions equal. 4.4 ms per estimate |
| F5, F7, F15 | Very dark and noisy faces, 60 fps with lamps near 60 and 120 Hz, still faces at 15 to 25 fps, denoised video: 4 wrong readings in 4,960 windows |
| F6 | Ramps of 3 and 4 BPM/s: silent. Steps: 72 of 240 read, always one of the two rates |
| F9 | Chewing and head bob at the size of the project's own benchmark: none in 960. The white-balance guard stops all but the arm with brightness alone, which the network refuses. Smaller head bobs: 10 of 120 |
| F10 | Key frames of a video stream, reported only: 13% without a pulse, live 0, four checks 0.8% |
| F11 d | 45 kinds of broken input and 772 single bad values: no reading, no error. Values outside 0 to 255 are refused |
| F16 | One minute of still face or white light: no session of 40 with a reading. Slightly green light: 3 of 40, live 0 |

## Found on the way, about the live site

- **Live reads chewing and head bobbing as a pulse** in all 720 windows of the project's own benchmark (`1b43878`), and still in more than half at 15% to 40% of that size. v2 is
  better here. A combination with live inherits this.
- **Live reads the ring of the light theme** in 31% of windows in a narrow window in a dark room. Condition 1 cures it.

## Deviations and slips

- Wrong predictions: I expected live to be ahead on plain real windows, it is level. I expected under 5% for two lamps (22.5%), under 3% for the ring (36%), 2% to 15% for coloured light (28%),
  over half at 10° (28%), and over 20% for chewing (none).
- The first push of this branch held no plan, a failed command had skipped the commit. The plan followed a minute later. Nothing had run in between.
- An endless loop in the two-lamp generator was found and fixed before the freeze.
- Added after the lock, without weight in the verdict: the four checks and the combination with live, the rendered ring, the second light model, finger-sensor waves, slowed real faces, smaller
  movements, the dark wall, the check on `afc40a3`. The ring was first measured with the camera off and then corrected.
- The test file grew after the freeze. The finished file gives the same results as the locked run in all 44 result files.
- The tests of the gate were tried on the repaired copy with changed texts (all pass), on weights that refuse everything and on v1 (both fail).

## Limits

The light is simulated. No lamp or screen was filmed, and nobody has measured how often such light occurs or how much of it reaches the wall. The real faces are 18 people from one dataset and one camera, without a
record of skin tone. v2 was trained on the recipe of my own v1 audit, so its good marks there count less than those on new probes. The same agent wrote the probes, the second models and the repair. No second reviewer rebuilt them this time.

## Reproduce

```sh
python -m unittest experiments.browser_v2.test_browser_v2_audit               # 24 tests, about a minute
python experiments/browser_v2/test_browser_v2_audit.py study R1 F2 F8          # rows of the plan, F8+ is the next block of seeds
python experiments/browser_v2/test_browser_v2_audit.py torch                   # or mlx, each with a fitting interpreter
python experiments/browser_v2/test_browser_v2_audit.py repair /path/to/folder  # the tried repair
BROWSER_V2_AUDIT_GATE=1 BROWSER_V2_RUNTIME=… BROWSER_V2_STYLES=… python -m unittest …   # the gate for a repaired version
```

Needs NumPy, Node and the git blobs. Rows on real people need the cached CC BY windows. R3 also needs the twelve new people, extracted with `extract_mcd_green.py` into `new-people/extracted`
in the scratch folder. They were deleted after this audit.
