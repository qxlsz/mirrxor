# MirrXor browser study

**Deprecated.** This historical study is retained for reproducibility.
See the [local Pulse research model](../pulse/README.md) for current work.

Run commands from the project root. With the prepared local build, start with

```sh
.private/env/bin/python browser/serve.py
```

Open **http://127.0.0.1:8754/** in Chrome. The preview serves files on IPv4
loopback and has no upload or inference endpoint. Ctrl+C stops it. Keep the
preview on a trusted single-user machine since other local processes can
read the converted model while the preview runs. Never forward this port.

Select RhythmFormer v0.2 or POS, then Start camera or Open video. Confirm
consent and use a steady, evenly lit solo shot at 30 fps for at least 20 s.
A 21 s or longer 640×480 H.264 MP4 works well. Keep the tab visible.
The provisional trace comes from POS. The final trace, quality and pulse
come from the labeled method. Stop cancels playback or analysis and clears
the view. The camera also releases when sampling completes. Stop before
starting another study.

## Build and rights

Use Node 20+ and npm and the existing Python environment described in
[MODEL-v02.md](../MODEL-v02.md). With Python 3.9 and dependencies installed,

```sh
npm --prefix browser ci --ignore-scripts
.private/env/bin/python browser/build.py
# Optional private neural conversion after reviewing model rights
.private/env/bin/python -m pip install onnx==1.17.0
.private/env/bin/python browser/export.py
.private/env/bin/python browser/serve.py
```

The converter uses the existing strict size and SHA-256 check and the local
.private/PURE_cross_RhythmFormer.pth. No downloads occur during conversion.
The output .private/rhythm.onnx stays outside the app. Redistribution rights
for the checkpoint and its derivative have not been established. Keep both
private. See the [model source license](../rhythmformer/LICENSE.txt).

**Only browser/space/** is the static Hugging Face Space package. The build
removes and recreates this generated directory using an allowlist of source, metadata,
OpenCV.js, the frontal-face cascade, ONNX Runtime Web and license files.
It has no checkpoint, ONNX model, benchmark fixtures, results or Python.
No deployment is needed. Outside the exact local preview origin the neural
selector is disabled and POS runs independently. Missing weights, runtime
failure or a two-minute inference timeout in the preview give a labeled POS
fallback. A flat or weak neural signal produces no estimate.

The app loads scripts, WASM and assets locally. OpenCV.js uses dynamic JS
bindings, so its CSP needs unsafe-eval. Connect requests are restricted to
the same origin. The page uses a local blob URL for a chosen video, samples
only video frames and always requests audio:false for camera capture.
No media recorder, persistent app storage, analytics or network media
transfer is used. Stop detaches media, revokes blob URLs, stops tracks,
terminates the worker, drops sample references and clears canvases. Browser
memory reclamation is managed by the engine, with no secure erasure guarantee.

## Method and limits

* OpenCV Haar detection at up to 360 px every ~120 ms checks face count,
  positioning and motion. The first face defines a fixed expanded crop.
  Smoothed forehead and cheek means feed POS. Colors are interpolated to
  30 Hz and nearest crops are selected for the neural path.
* POS uses 48-sample overlap-add normalized color projections. Neural input
  is globally standardized RGB, shape 1 × 160 × 3 × 128 × 128. The export
  replaces a broadcast gather with direct region selection because all
  heads share routes. Four windows starting at 0, 147, 293 and 440 are
  standardized separately and crossfaded to 600 samples in a WASM worker.
* The peak in a Hann-windowed 42–180 bpm spectrum sets pulse. Quality is the
  largest seven-bin share of band power. The app withholds pulse below 18%,
  at POS amplitude below 0.0001, or on structural failures including gaps
  over 210 ms, fewer than 300 samples, motion and detected multiple faces.
  The file bitrate proxy uses total bytes at assumed 30 fps. A native center
  tile checks 8-pixel block edges. Audio tracks can inflate the bitrate proxy.
* This is a browser adaptation. Canvas scaling, decoder colors, frame drops,
  detector equalization and compression checks differ from offline Python.
  Face detection can fail or miss additional people. Motion and periodic
  illumination can create convincing false peaks. Quality is not calibrated
  confidence. The benchmark does not establish clinical validity. No medical,
  monitoring, surveillance or identification use.
* Requires requestVideoFrameCallback, blob playback and WebAssembly, plus
  SIMD for neural inference. Codec support varies. Capture runs at playback
  speed. High-resolution sources, slow devices, background tabs and limited
  memory can cause rejection or browser termination. The resampled crop
  buffer alone is ~29.5 MB, alongside original crops and WASM allocations.
  Choose POS on constrained devices. Camera permissions may be blocked in
  embedded frames. No physical camera, mobile device or hosted Space tested.

## Reproduce local verification

Run `node --test browser/signal.test.mjs` for synthetic POS and flat-signal
checks. These require only Node and use no participant files or model.

Full verification requires Google Chrome, FFmpeg with libx264 and authorized
private sample1.avi, sample1.csv and sample1-crf43.mp4 as prepared by the
[v0.2 benchmark](../MODEL-v02.md). Keep derived files private.
With the preview running and no active study, use a second terminal.

```sh
.private/env/bin/python browser/export.py --parity
sh browser/fixtures.sh
npm --prefix browser run parity
npm --prefix browser test
```

The fixture script derives the expected rate locally and refuses overwrites. Skip it if fixtures already exist.
The parity script intercepts a browser request in Playwright to provide
identical input crops without adding any media route to the preview.
On this Mac, the unmodified Python waveform took 3.93 s with four threads.
Headless Chrome single-thread WASM took 7.12 s including 0.15 s session
load, excluding capture. Over 600 normalized values RMSE was 3.65e-7,
maximum absolute difference 1.32e-6 and cosine similarity above 0.999999.
This comparison isolates inference and stitching from video preprocessing.

Headless file RhythmFormer and fake-camera POS each matched the private
contact reference within two bpm on the smoke fixture. Tests also check blank video, heavy compression, two
faces, denied and absent cameras, mid-capture Stop, automatic release,
cleared outputs, viewport overflow, and an allowlist of bodyless loopback
GETs. Desktop and mobile screenshots use an idle screen. These are smoke
tests on one subject, with no new population accuracy claim.
