# Pulse 0.3 window scoring in Blood

Research only. Use local, explicitly consented samples. Correlated noise can
produce false readings. Never use the output for care, monitoring, screening,
identification or decisions about people.

## Build and test

Tested with [Anomaly Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26)
on macOS arm64. Follow the [official guide](https://github.com/anomalyco/blood/tree/v0.0.26/docs/guide).
For this run the release archive was extracted into a temporary directory
after verifying its SHA-256 against GitHub release metadata
(`d057a989731a975d68da322a5cee546b72dff5a0553ae9a7df0bf3cdbe2bf028`
for macOS arm64). HOME and the compiler cache were isolated there.

From this directory, with that compiler on PATH, run

```sh
out=$(mktemp -d)
blood --version
blood check && blood lint && blood test --release
blood build --release -o "$out/pulse"
# Optional comparison using a trusted Pulse 0.3 checkout and its Python environment
python -B parity.py "$out/pulse" /path/to/pulse
```

## Native interface

Run `"$out/pulse" --consent < window.csv` once per window. The flag records
the caller's confirmation for this invocation. The executable uses stdin and
stdout, with no Python dependency or model download. Supply up to 256 KiB of
plain numeric CSV without labels or quotes.

* First row contains 35 finite linear scoring coefficients in Pulse feature
  order, converted to float32. The caller must verify their provenance and
  integrity. This package includes no fitted model or safetensors loader.
* Next 600 rows cover 20 seconds at 30 Hz. Each row contains nine finite
  values in [0,255], ordered R,G,B for region 0, then region 1, then region 2.
  The caller handles decoding, detection, timestamps, short/low-fps/face/gap
  flags and resampling. Never submit windows rejected upstream.
* Output is one JSON object with bpm, pos_bpm, quality and reasons. Abstentions
  have null rates. Invalid CSV or missing consent exits unsuccessfully.
  Keep input and output private.

The executable implements the color-jump check, POS and chrominance traces,
clipping, Hann spectra, all 35 ranking features, linear scoring, quality and
abstention. It computes selected DFT bins directly. Floating-point differences
from NumPy FFT and reductions may change close ties and threshold decisions.
This is a standalone integration at the resampled window boundary. The video
pipeline and frozen Python implementation remain unchanged.

## Synthetic comparison

The harness imports the reference fixture, resampling, feature extraction and
estimation functions. It never calls the model loader. With all-one synthetic
coefficients and seed 123, all 11 complete JSON results matched Python,
including six-decimal quality. Accepted rates were 60, 90 and 120 BPM
(quality 0.884461, 0.854385 and 0.855051). Flat, white, smoothed and shared
noise controls, 36/39/186 BPM and a custom lighting jump abstained.
Each of 35 one-hot coefficient probes also matched on shared noise at seed
456. These comparisons test output parity only. Fitted-model parity, real
video accuracy and clinical validity remain untested.

Reference source SHA-256 values for reproduction

```text
5fd3b0654a9d19af80d88dfc2b0406a3172f348f59287567acc7ef61e15cca92  pulse.py
f36ca22ae02d72706a1360193f2663f8a0ee02f81e3a46e5d9323a238f6b3585  controls.py
```
