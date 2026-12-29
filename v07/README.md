# v0.7 ordered face patches

Research only. Follow [the MCD attribution, consent and privacy restrictions](../pulse/README.md#provenance-and-reproduction).
No clinical use or decisions about people. Use fresh private storage for each
experiment. Never publish participant data, fitted weights or per-window outputs.

Each frame supplies three little RGB images. Split the original forehead,
left cheek and right cheek boxes into 2×2 row-major cells and area-average
each cell independently. Preserve the original regional means separately
for v0.4 and structural checks. Interpolate valid frames to 30 Hz, pool
triplets, normalize each pixel channel by its temporal mean and compute
G−R and G−B per pixel. Band-limit to 0.6–3.3 Hz, standardize, clip to ±3
and scale by 0.5. Filtering uses the entire 20 seconds, so inference is offline.

Each 10 Hz step sees 3×2×2×2×9 ordered inputs with reflected time padding.
The shared 217×16 matrix (including a constant input) learns joint spatial
and temporal filters. Squaring and a learned 16×1 readout predict the pulse
wave. BloodTorch trains all 3,488 parameters using 100 full-batch SGD steps
at 0.025 on 8,192 examples. NumPy prepares data and runs inference.

## Synthetic only

Use the [temporal build environment](../temporal/README.md) with BloodTorch
64da953a8965aefc2c86ad137e99f692e350aa66. The CUDA payload consists solely
of main.blood, build.sh and run.py from this directory. In isolated staging
with the pinned tarball, CUDA_DRIVER and CUBLAS set, run

```sh
sh build.sh lib.tgz --zig
python -u run.py
```

Seeds 1729 and 1730 produce independent training and validation signals
with spatially varying amplitude, regional motion, shading, drift and noise.
The portable checkpoint.npz stores little-endian float32 w and v.
Verify its SHA-256 against the originating run before adaptation.

## Local only

From the repository root with Blood 0.0.26, the pinned checkout, FFmpeg,
curl and pulse/requirements.txt installed, run

```sh
umask 077
export PYTHONPATH=pulse VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
sh v07/cpu.sh /path/to/blood-torch
sh v07/build.sh /path/to/blood-torch --check
python v07/test_v07.py
python v07/check_cpu.py
```

After reviewing permissions, use only FIT at the pinned MCD revision.
Set LOCK to the v07-audit lock identifier before fitting.

```sh
python v07/prepare_fit.py --consent
python v07/develop.py cpu --consent --start .private/cpu.npz --sha256 "$(shasum -a 256 .private/cpu.npz | cut -d' ' -f1)" --lock "${LOCK:?}"
python v07/develop.py gpu --consent --start .private/checkpoint.npz --sha256 "${GPU_SHA256:?}" --lock "${LOCK:?}"
```

Each outer fold excludes ranks matching its index modulo four. From the
remaining ordered ranks reserve every fourth starting at index zero for
inner validation. Fit on the others using contact peak frequency and phase
estimated from the training pixels. Select the minimum fraction of spectral
power within ±3 BPM from 0.25, 0.40 and 0.55 by maximizing within-five
count minus four times over-ten count minus 0.02 times total absolute
error on accepted validation windows. Break ties toward lower thresholds.
Refit on all remaining ranks. Only accept peaks at 55–165 BPM when each
half agrees within 10 BPM. Refit v0.4 with frozen settings on the same
outer training participants. The full refit scores only synthetic controls,
replicating each fixture region into its four pixels.

Keep .private/{cpu,gpu}/pairs.json and the five checkpoints per start
local for the paired audit. Delete generated recordings, traces, compressed
copies, patch caches, private rows, fitted weights and logs after audit.
This is development evidence only. Replay and holdout remain closed.
