# Compression gate regression cases

Twelve cases for how the pulse gates behave under video compression. Seven run on
synthetic input. Five are specified against the private held-out fixtures and are
checked here only through the aggregates already committed in
[results.json](../results.json), [results-v02.json](../results-v02.json) and
[training/results.json](../training/results.json).

No production code or threshold is changed. No recordings, labels or participant
values are read or written. The frozen specification is [fixtures.json](fixtures.json),
with its digest in `freeze.sha256`.

## Run

From the repository root, with FFmpeg (libx264, libvpx) on the path. Tested with
Python 3.9, FFmpeg 9.1 and the pinned [requirements.txt](../requirements.txt).

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v compression.test_synthetic compression.test_encodes compression.test_spec
```

Expected: 45 tests, OK, 17 expected failures, about 20 seconds. The encode tests
write clips to a temporary directory and remove them. They skip without FFmpeg.

## How to read the results

| Test name | Meaning |
|---|---|
| `test_control_*` | Positive control. The gate does the right thing on an input where the right answer is not in doubt. Must pass. |
| Expected failure | Asserts the **correct** behaviour. The current gates do not deliver it. A wrong acceptance is never asserted as correct. |
| `test_pinned_*` | Records what the code does today so a change is visible. Not a target. |

When a gate is fixed, its expected failure turns into an unexpected success and the
run fails. Remove the marker and the matching entry in `fixtures.json`, then refresh
`freeze.sha256`.

## Known failures

All 17 fail on their intended assertion (checked by running them with the marker
removed).

| Case | Input | Correct | Observed today |
|---|---|---|---|
| 1 Null acceptance | 300 seeded windows of white noise, no pulse | At most 5% accepted | 29% accepted |
| 1 | Same, AR(1) 0.8 noise | At most 5% | 56% |
| 1 | Same, AR(1) 0.95 noise | At most 5% | 82% |
| 2 Band edge | 36 BPM tone | Abstain | Reports 43 BPM |
| 2 | 39 BPM tone | Abstain | Reports 42 BPM |
| 2 | 186 BPM tone | Abstain | Reports 179 BPM |
| 4 Blockiness | 30-level stripes on an 8 px grid shifted 3 px | Score above 3 | 0.0 |
| 4 | 30-level stripes on a 64 px grid | Score above 3 | 1.76 |
| 5 Missing bitrate | CRF 51 clip, same packets remuxed to Matroska | Compression flag | No flag |
| 5 | CRF 51 clip as VP9 WebM | Compression flag | No flag |
| 6 Laundering | CRF 51 clip re-encoded at H.264 CRF 12 | Compression flag | No flag |
| 6 | CRF 51 clip re-encoded as MJPEG | Compression flag | No flag |
| 7 Parity | CRF 51 clip at 60 fps | Same verdict offline and in browser | Offline rejects, browser accepts |
| 7 | CRF 51 clip with 256 kbit/s audio | Same verdict | Offline rejects, browser accepts |
| 8 Monotonicity | MCD held-out, source against CRF 28 | 0 windows newly accepted after encoding | 4 of 16 |
| 9 Matched drift | Six MCD windows accepted on both | Encoded MAE within 10 BPM | POS 17.67, pooled 18.50 |
| 10 Method disagreement | Two EMPD windows accepted by both methods | None over 10 BPM | Both, for both methods |

Case 3 (amplitude floor) has no known failure. A clean 0.01 grey-level tone is
accepted and 0.005 is rejected. Which is right is undetermined, so both are pinned.

Positive controls that pass: 84, 50, 120 and 165 BPM pulses in noise read within
2 BPM, static colour abstains, in-band tones at 45 and 177 BPM are read correctly,
sub-level pulses that vanish under 8-bit rounding abstain, aligned 8 and 16 px grids
are flagged, a smooth noisy image is not, a clean CRF 12 clip is not flagged, a
CRF 51 MP4 is, and the two pipelines agree on both of those.

## Findings from the committed aggregates

* **Compression turned abstentions into acceptances.** On MCD, source and CRF 28
  each accept 10 of 16 windows but share only 6. Four windows that abstained on the
  source were accepted at CRF 28. By subtraction of the committed sums their POS
  mean absolute error is 38.5 BPM.
* On the six shared windows POS MAE goes from 2.33 to 17.67 BPM.
* On EMPD at CRF 28 the two windows accepted by both methods are each more than
  10 BPM off for both methods, POS low (bias −34) and RhythmFormer high (+28).
* CRF 43 is rejected only by the bitrate figure in container metadata. No committed
  result contains a `compression_or_low_resolution` flag, so the blockiness check
  did not fire on any of the 20 CRF 43 windows. Cases 5 and 6 show two ways a file
  reaches the estimator without that figure being low.

The noise results are a plausible account of the first finding, not a demonstrated
one. No real trace was examined.

## Cases that need the private fixtures

Cases 8 to 10 are frozen from committed aggregates and checked for drift. Cases 11
and 12 are specified in `fixtures.json` and not yet measured:

* **11.** Stream-copy the existing CRF 43 clips to Matroska and score them, so the
  path with no bitrate metadata has a recorded result. The README mentions 11 of 16
  accepted at fitted MAE 37 BPM before the gate existed. No results file holds it.
* **12.** Add CRF 18, 23, 33 and 38 and publish minimum and maximum
  bits/pixel/frame per condition, signed bias and over-10 counts.

`checks.newly_accepted` gives the case 8 count from paired window rows without
reference labels.

## Limits

* All 20 held-out windows have been scored already. Cases 8 to 12 are regression
  replays. They cannot justify a threshold.
* The 5% null target and the 10 BPM criterion are test criteria. The second is the
  `over_10` convention in [protocol-v02.md](../protocol-v02.md). Neither is a
  proposed production value.
* Pinned noise counts were measured with numpy 1.26.4. Encode verdicts depend on
  the FFmpeg build. The CRF 51 clip sits at about 0.003 bits/pixel/frame against
  the 0.005 gate.
* The browser gate is mirrored in Python from one line of `browser/site/app.js`.
  A control test fails if that line changes. The browser itself is not run.
* Synthetic clips contain no face, so only the per-frame compression flags are
  exercised on them.
