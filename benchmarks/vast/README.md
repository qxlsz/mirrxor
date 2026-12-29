# Synthetic Pulse CUDA comparison

This directory contains benchmark code only. No rental or account mutation is part of the benchmark. It uses the reviewed synthetic generator from the sibling `blood-benchmark` checkout. No camera inputs, recordings, weights, or training data are needed.

## Local preparation

From the repository root with Python 3.12 and the sibling checkout present, run

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install vastai==1.15.1 numpy torch
mkdir -p .private
.venv/bin/python benchmarks/vast/stage.py .private/rank
PYTHONPATH=.private/rank .venv/bin/python benchmarks/vast/test_run.py
.venv/bin/python .private/rank/run.py --cpu-test
```

The staging destination must be new. The generator is pinned by SHA-256. Review changes before updating its digest. For a preauthorized Vast session, keep the scoped CLI key in the local user config with mode 0600. Use `.venv/bin/python benchmarks/vast/preflight.py` to print only the instance count and whether the authenticated user reports unrestricted instance read and write categories. Check the [permission model](https://docs.vast.ai/cli/permissions) and [CLI setup](https://docs.vast.ai/cli/hello-world). Never pass the key in arguments or forward it to a host.

## GPU procedure

Transfer **only** the four regular files `main.blood`, `build.sh`, `run.py`, and `task.py` from staging. Never sync a checkout, virtual environment, SSH directory, or cache. Use a disposable Linux x86-64 container with a dedicated NVIDIA GPU, CUDA 13 driver and cuBLAS. The tested image was `pytorch/pytorch:2.9.1-cuda13.0-cudnn9-devel`.

Use `linux.sh` as the Bash command body on the GPU host. Supply a trusted tar stream on stdin containing exactly the four named files at its root. The script extracts them into a fresh temporary directory and installs public dependencies in the disposable image. Keep supervision and cleanup external. Retain only the stage markers, failed line number, allowlisted diagnostics and numeric benchmark JSON. Never log raw remote output or SSH details.

The script runs `python -u run.py --only torch` first, so the baseline survives a subsequent build failure. It uses the hash-pinned Zig 0.13.0 wheel for Clang 18.1.6, avoiding a dependency on the image's apt repositories. It links and runs a CUDA driver and cuBLAS probe, verifies the Blood binary and upstream source digests, emits Linux LLVM IR and links the objects directly to the detected libraries. Finally it runs `python -u run.py --only blood`.

For local checks with Blood 0.0.25 on PATH, use the pinned checkout and generate the Linux IR without requiring an NVIDIA driver.

```sh
git clone https://github.com/tribaxat/blood-torch.git .private/upstream
git -C .private/upstream checkout --detach 64da953a8965aefc2c86ad137e99f692e350aa66
sh benchmarks/vast/build.sh .private/upstream --check
(cd .private && sh ../benchmarks/vast/build.sh upstream --linux-ir)
```

The build stages a temporary copy of the pinned upstream library and uses a Linux link stanza for the upstream CUDA driver bindings. The [upstream CUDA package](https://github.com/tribaxat/blood-torch/tree/64da953a8965aefc2c86ad137e99f692e350aa66/gpu) targets Windows and sm_86. The root CPU package refuses CUDA transfers. [Hemera 0.60](https://github.com/aahmed-se/hemera/tree/v0.60.0) has no documented matching CUDA training backend and is excluded.

## Measurement

The fixture uses seed 20261228 and 53,515 rows by 35 features. Both frameworks train the same FP32 ridge model from identical starting weights, with 200 full-batch SGD steps at rate 0.19 and ridge 0.4. The CUDA tape supports add, multiply, sum and matmul. Both implementations use negated targets and multiply the sum of squared residuals by 1/53,515. Both transfer the same inputs on every step, read loss and gradient back synchronously and update weights on CPU. This measures end-to-end host-managed training including transfers, with setup and result printing excluded.

Each backend runs in its own process. The first five steps are excluded from median and p95 wall times. The harness checks all pre-update losses, the first gradient and final weights against a float64 NumPy trajectory with absolute tolerance 1e-5 and relative tolerance 1e-4. A mismatch fails the run. NVML samples device-wide memory every approximately 2 ms including setup and CUDA context. Samples can miss short peaks. PyTorch allocator peak is a separate measurement.

## Single-run result

On 2026-12-28 Pacific, an RTX 5060 Ti with driver 580.178.04 completed the matched test. Both frameworks passed all correctness checks. PyTorch ran first. BloodTorch took 11.3% longer at the median in this transfer-heavy workload. One run cannot establish a general framework ranking.

| Backend | First step ms | Warm median ms | Warm p95 ms | NVML baseline MiB | NVML sampled peak MiB | Max absolute error in loss / first gradient / final weights |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| PyTorch 2.9.1+cu130 | 214.367 | 2.51652 | 2.60116 | 467.125 | 678.3125 | 4.29e-9 / 1.24e-8 / 2.44e-8 |
| BloodTorch 0.5.0 | 71.149 | 2.79976 | 2.82120 | 467.1875 | 620.3125 | 1.52e-9 / 1.24e-8 / 2.44e-8 |

PyTorch reported an allocator peak of 25,393,664 bytes. No comparable BloodTorch allocator figure was collected.

## Cost and cleanup

Require a fresh unique label, an empty preflight inventory, a short supervised deadline and independent cleanup before creating any contract. Reserve for disk, both transfer directions, image pull, setup and cleanup time as well as compute. Disable automatic retries of creation. Record the returned contract ID immediately. On ambiguous creation, reconcile only a unique new label and machine match. Arm an independent [container timer](https://docs.vast.ai/guides/instances/docker-environment) using only the provider's own instance identity before sending source. Keep a separate awake supervisor for boot failure and client disconnect. On any error, timeout or completion, destroy only the recorded contract and verify its absence with a fresh inventory. [Stopped instances still incur charges](https://docs.vast.ai/guides/reference/faq/billing). Review charges by contract after cleanup.

## Temporal pretraining

Use the same Python environment on macOS with caffeinate and the sibling
`temporal-blood` checkout at `0607cbde6b7ccecd231b1ab2ecd8a78736b84a7c`.
Run `python benchmarks/vast/test_temporal.py` for offline tests and
`python benchmarks/vast/temporal.py` for a read-only access and offer check.
The temporal job replaces the four benchmark inputs with exactly three
SHA-256-pinned regular files from temporal/ (main.blood, build.sh, run.py).
Only synthetic signals are generated on the GPU host. The script reuses the
benchmark toolchain and CUDA probe. It skips the PyTorch baseline.

Only with separate spending authorization, `--once` creates one rental.
The local receipt directory under .private/temporal-vast blocks retries after submission and limits
boot attempts to three distinct machines. Keep it intact. The budget estimate reserves $4 for one attempt
including 12 hours of compute at $0.17/hour, 48 GB at $0.25/GB/month
prorated over that period and 1 TB each way at $0.000014/GB. This leaves
$3 of the $15 ceiling unused even after three attempts. These are conservative estimates, not a
provider-enforced spending cap. Verify contract pricing and invoices.

An independent local process starts before creation and initiates cleanup
on parent exit or at 660 seconds. The container watchdog uses the provider's
own container identity and a 780-second absolute deadline from local setup.
The main process always requests destruction on exit and checks inventory.
If verification fails, inspect the private receipt and account immediately.
After cleanup, run `python benchmarks/vast/verify_temporal.py .private/temporal-vast/temporal-*`
to check the SHA-256, reproduce SGD in NumPy and compare both parameter
matrices, training loss and synthetic validation loss. Keep all outputs local.

## Spatial patch pretraining

Use the same supervisor and limits with the sibling `v07-blood` checkout at
`4d6642f234297265606d456511370a6e1e97a34d`. Run
`python benchmarks/vast/spatial.py` for a read-only check. It verifies the
three pinned source files in `v07/` and runs a 100-step NumPy reference on
synthetic 2×2 patches across three regions. Before spending, check the
Linux IR build using Blood 0.0.25 and the pinned BloodTorch checkout.

With explicit spending authorization, `python benchmarks/vast/spatial.py --once`
uses separate receipts in `.private/v07-vast/v07-*`. Preserve these across
attempts. Verify zero remaining instances and reconcile all invoice items
for every recorded contract. After teardown, pass the successful receipt
directory to `python benchmarks/vast/spatial.py --verify` to check the
checkpoint digest, both updated matrices (217×16 and 16×1), and losses
against the local reference. Keep receipts and checkpoints outside Git.
