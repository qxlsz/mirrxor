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
