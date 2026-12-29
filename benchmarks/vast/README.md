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

Transfer **only** the four regular files `main.blood`, `build.sh`, `run.py`, and `task.py` from staging to a new empty directory. Never sync a checkout, virtual environment, SSH directory, or cache. Obtain public dependencies directly on the host. Use a dedicated single NVIDIA GPU, CUDA 13 driver and cuBLAS, Linux x86-64, Clang 18, Blood 0.0.25, CUDA-enabled PyTorch, NumPy and nvidia-ml-py. Make libcuda and libcublas visible to the linker and runtime. From the staging directory run

```sh
git clone https://github.com/tribaxat/blood-torch.git upstream
git -C upstream checkout --detach 64da953a8965aefc2c86ad137e99f692e350aa66
sh build.sh upstream
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python run.py
```

The build stages a temporary copy of the pinned upstream library and uses a Linux link stanza for the upstream CUDA driver bindings. Use `sh build.sh upstream --check` for a compiler check without linking. The [upstream CUDA package](https://github.com/tribaxat/blood-torch/tree/64da953a8965aefc2c86ad137e99f692e350aa66/gpu) targets Windows and sm_86. The root CPU package refuses CUDA transfers. [Hemera 0.60](https://github.com/aahmed-se/hemera/tree/v0.60.0) has no documented matching CUDA training backend and is excluded.

## Measurement

The fixture uses seed 20261228 and 53,515 rows by 35 features. Both frameworks train the same FP32 ridge model from identical starting weights, with 200 full-batch SGD steps at rate 0.19 and ridge 0.4. The CUDA tape supports add, multiply, sum and matmul. Both implementations use negated targets and multiply the sum of squared residuals by 1/53,515. Both transfer the same inputs on every step, read loss and gradient back synchronously and update weights on CPU. This measures end-to-end host-managed training including transfers, with setup and result printing excluded.

Each backend runs in its own process. The first five steps are excluded from median and p95 wall times. The harness checks all pre-update losses, the first gradient and final weights against a float64 NumPy trajectory with absolute tolerance 1e-5 and relative tolerance 1e-4. A mismatch fails the run. NVML samples device-wide memory every approximately 2 ms including setup and CUDA context. Samples can miss short peaks. PyTorch allocator peak is a separate measurement.

## Cost and cleanup

Require a fresh unique label, an empty preflight inventory, a short supervised deadline and independent cleanup before creating any contract. Reserve for disk, both transfer directions, image pull, setup and cleanup time as well as compute. Disable automatic retries of creation. Record the returned contract ID immediately. On ambiguous creation, reconcile only a unique new label and machine match. Arm an independent [container timer](https://docs.vast.ai/guides/instances/docker-environment) using only the provider's own instance identity before sending source. Keep a separate awake supervisor for boot failure and client disconnect. On any error, timeout or completion, destroy only the recorded contract and verify its absence with a fresh inventory. [Stopped instances still incur charges](https://docs.vast.ai/guides/reference/faq/billing). Review charges by contract after cleanup.
