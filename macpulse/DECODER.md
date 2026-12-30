# Pulse v0.4 on Apple Silicon

Use only with informed consent. These checks exercise software parity with a
frozen research candidate. They establish no accuracy on people or live cameras.

Use native arm64 Python with Metal. Runtime versions tested were Python 3.12.16,
mlx 0.33.0, numpy 2.6.0, opencv-python 4.14.0.94 and safetensors 0.8.0.
Use OpenCV 4.x for its Haar cascade API. The independent verifier also needs
gguf 0.19.0 and av 19.1.0. The verifier can emit duplicate AVFoundation class
warnings from the two bundled FFmpeg builds. The app path does not import PyAV.

Keep the authorized frozen model.safetensors and config.json locally in
ignored .private/macpulse/ and check both against pulse/v04.sha256.
From the repository root, export once to a new file and then verify.

```sh
python -m macpulse.weights .private/macpulse/model.safetensors .private/macpulse/model.gguf
python -m macpulse.verify .private/macpulse
```

The custom reader accepts only this canonical GGUF v3 layout with one
35-element F32 ranker, pinned provenance and exact payload digest. The GGUF
SHA-256 is `82eb47b31a9208fac41418bef21715b1cc2b5d3cce5f2f291bab14a219a00bc1`.
The application owns the architecture and preprocessing.

For public CI without owner-local weights, `macpulse/fixtures.py` generates
deterministic runtime-only synthetic `.safetensors` and GGUF v3 fixtures with
a distinct non-production architecture (`mirrxor_pulse_synthetic_fixture`) and
disjoint SHA-256 digests. Production loaders (`macpulse.weights.load_weights`,
default `PulseDecoder(path)`, `mac_app.capture.run`, and `pulse/v04.py`) reject
these fixtures by default (`python -m unittest macpulse.test_fixtures`).
Explicit real-model parity tests remain separate in `macpulse/verify.py` and
`mac_app/test_real_model_parity.py`.

## Streaming

```python
from macpulse.decoder import PulseDecoder

decoder = PulseDecoder(".private/macpulse/model.gguf")  # or model.safetensors
result = decoder.push(frame_bgr, timestamp_seconds)
```

Pass uint8 BGR frames in order with strictly increasing monotonic capture times.
Call decoder.reset() on stop, restart or capture changes. Only show a reading
when bpm is present. Clear the display on capture loss or pause since no new
push can invalidate stale state then. The first 20-second window ends one 30 Hz
sample after the final capture. Subsequent evaluations advance by at least one
second on incoming frames. Overlapping windows reuse observations. The frozen
offline script uses disjoint windows.

- reading_id increments per evaluation. window_start and exclusive window_end
  are seconds on the input clock, initially None. progress measures time filled.
- status is collecting, accepted or a rejection reason. Missing face, capture
  flags and gaps over 0.55 seconds immediately clear cached readings.
  Nonmonotonic or nonfinite timestamps also reset the window. The sequence
  number survives these resets so the UI consumes each evaluation once.
- Repeated ROI samples and very quiet tails withhold the current estimate.
  A rolling 0.6-second guard rejects sustained sparse changes or tiny
  fluctuations in ROI green means before scoring. On freeze only the short
  activity history is kept to detect recovery. A new full window is required.
  These checks are heuristic. They can miss changing artifacts or reject faint
  signals and do not prove that a camera feed is live.
- rois are pixel (x, y, width, height) tuples. trace contains the mean green
  channel across the three regions for each observed frame with regions.
  Missing frames are omitted. It is raw optical intensity, with no pulse
  waveform inferred by the ranker.
- bpm_axis and scores pair 42–180 BPM with tilted model scores when ranking
  ran. Scores can exist on an abstention. They are neither probabilities nor
  permission to override the gates.

## Verification on Apple M5 Max

MLX reported Metal available and Device(gpu, 0). The GPU executes the
139-by-35 matrix-vector product and frequency tilt in F32. OpenCV handles
tracking and ROI extraction on CPU. NumPy performs resampling, POS, CHROM,
FFTs, feature construction, peak selection and quality checks on CPU.
The two loaders returned identical MLX scores. All 60 accepted and 200
rejected synthetic windows matched the original v0.4 result dictionaries.
Maximum absolute score difference versus NumPy was 6.72e-7 (rounded up).
F32 rounding can matter near ties and gate thresholds.

The independent GGUF reader verified metadata and tensor contents. Tampered
headers and payloads failed loading. Both formats also matched the original
video path on a synthetic 90 BPM case and a flat abstention using a fixed
face box and in-memory frames. No physical camera was accessed.

| Timed operation | Median ms | p95 ms |
| --- | ---: | ---: |
| NumPy rank | 0.00129 | 0.00142 |
| MLX rank including conversion, synchronization and readback | 0.147 | 0.190 |
| Original estimate from resampled RGB | 3.264 | 3.605 |
| MLX-backed estimate from resampled RGB | 3.374 | 3.598 |

One warm run used five warmups, 500 single-window rank calls and 100 estimates
per implementation. Capture, detection and resampling were excluded. GPU
dispatch overhead outweighed compute savings for this small ranker.
