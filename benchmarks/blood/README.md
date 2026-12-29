# BloodTorch, Hemera and PyTorch on a synthetic pulse ranker fit

An independent check of two machine learning libraries written in [Blood](https://github.com/anomalyco/blood), [tribaxat/blood-torch](https://github.com/tribaxat/blood-torch) and [aahmed-se/hemera](https://github.com/aahmed-se/hemera), against PyTorch. All three train the same 35-weight ranker on the same synthetic data on one Mac. **No real recordings, labels or model weights are used or produced.**

**Result.** All three ran here and reached the same answer. PyTorch was fastest per step by 10x or more. BloodTorch used the least memory, 18 MB against 91 MB for Hemera and 330 MB for PyTorch. Neither Blood library is a reason to move the Pulse fit off NumPy, which already solves it exactly in one call.

| | Warm step | Against PyTorch | Peak memory | Whole process, 200 steps |
| --- | ---: | ---: | ---: | ---: |
| PyTorch 2.16.0, CPU, 1 thread | 0.262 ms | 1.0x | 330 MB | 1.00 s |
| Hemera 0.60.0, `accelerate` | 2.645 ms | 10.1x | 91 MB | 0.64 s |
| BloodTorch 0.5.0, CPU tape | 4.128 ms | 15.7x | 18 MB | 0.84 s |
| Hemera 0.60.0, `reference` (pure Blood) | 13.620 ms | 51.9x | 93 MB | 2.87 s |
| Hemera 0.60.0, `metal` | 22.368 ms | 85.2x | 119 MB | 4.57 s |

Medians of 7 processes on an Apple M5 Max that was busy with other work. [RESULTS.md](RESULTS.md) has every variant, the ranges and the numerical checks. [results.json](results.json) has the raw summary.

## What was run

[pulse/train.py](../../pulse/train.py) fits one 35-weight ranker shared over 139 BPM candidates. Each 20 s window gives a 139 x 35 block of spectral features and a Gaussian target around its label, and the weights solve `(X'X + 0.4 I) w = X'y`. [task.py](task.py) builds blocks of the same shape and row order from an integer generator, 385 windows as in `pulse/config.json`, which makes 53,515 rows. It states the same objective as a loss:

```text
loss(w) = mean((X w - y)^2) + (0.4 / 53515) * sum(w^2)
```

This loss has the same minimizer as the committed solve. Every variant then does the same work.

| Matched | How |
| --- | --- |
| Data and initialization | The same three FP32 files, checked by SHA-256. Weights start from the same 35 values |
| Precision | FP32 tensors everywhere. The reference is float64 NumPy on those files |
| Workload | One graph: `r = X @ w - y`, `mean(r * r) + sum(w * w) * penalty`, reverse-mode gradient, the library's plain SGD |
| Steps | 200 full-batch updates at rate 0.19. The first 5 are excluded from the warm median |
| Timing | Per step, from clearing gradients to the finished update, including reading the loss back |
| Memory | Peak resident set size of the process, as the kernel reports it at exit |
| Process | A fresh process per trial with a scrubbed environment, 7 trials per variant in rotation |

## Compatibility on this host

- **BloodTorch** documents only Windows x64 and ships no macOS binary. Its unmodified source at commit `64da953a` built with the Blood 0.0.25 macOS arm64 release. That commit is 7 commits after the v0.5.0 tag with identical library source. Its own `blood test` passed 183 of 183 here. The program in [bloodtorch/main.blood](bloodtorch/main.blood) uses its public tape API only.
- **Hemera** 0.60.0 installed from its release wheel for macOS arm64 on Python 3.15.3. It offered `reference`, `parallel`, `accelerate` and `metal`.
- **PyTorch** 2.16.0 from PyPI on the same interpreter, with CPU and MPS.

## Numerical agreement

- **Same weights.** Every variant ended within 1.3e-8 relative of the float64 loss and within 1.0e-7 of the float64 weights. All ended 0.84% above the closed-form optimum, which is what 200 steps of gradient descent reach on this problem (condition number 6,320).
- **Gradients.** At the start, PyTorch and Hemera `accelerate` were within 4.3e-7 relative of the float64 gradient, and Hemera `metal` within 6.1e-8. Hemera `reference` and BloodTorch were within 7.4e-6. An FP32 matrix product that adds one row at a time has the same maximum error, 1.4e-6.
- **Hemera prints a loss that is 0.017% low.** At the start it reports 0.0258324463 where float64 gives 0.0258368446. Adding the 53,515 squared residuals one at a time in FP32 reproduces Hemera's value in every bit ([task.py](task.py) `sequential_loss`). Its gradient is unaffected. Treat a Hemera loss over many elements as accurate to about four digits.
- **Repeatable.** Each variant printed identical losses and weights in all 7 processes.

## Compilation, overhead and unavailable backends

These are kept apart from the warm step.

- **Ahead-of-time compilation.** The BloodTorch program built in 1.5 s with an empty compiler cache and 0.2 s with a warm one. That is in no timing above.
- **Compilation at run time.** `torch.compile` spent about 0.4 s in its first step and its warm step was within noise of eager PyTorch. `hm.compile` cached one plan and reused it 399 times with no measurable gain on this graph.
- **Startup.** PyTorch needs about 1.0 s and 325 MB before the first step. Hemera needs 0.11 s and 68 MB. The BloodTorch binary needs 4 ms and 17 MB. For this 200-step job the whole PyTorch process took as long as the BloodTorch one.
- **Inside a BloodTorch step.** Backward takes 3.3 ms of 4.1 ms. The tape owns its inputs, so each step also copies X and y, which costs 0.11 ms.
- **GPU paths ran but did not help.** PyTorch MPS was 2.2x slower than one CPU thread and Hemera Metal was the slowest variant. The model has 35 weights and the loss is read back every step, so this says little about either GPU backend on larger models.
- **Unavailable here.** PyTorch CUDA (the macOS build has none), Hemera WebGPU (needs the optional `wgpu` package, not installed) and BloodTorch CUDA. The BloodTorch package built here links no accelerator and refuses a CUDA tensor with `TensorError.UnavailableDevice`. Its CUDA tensors and tape are a separate build that needs an NVIDIA GPU and the CUDA toolkit. None of these has a number.

## Limits

- **One busy machine.** The one-minute load average was 45 at the start and 21 at the end on 18 cores. Differences under 2x, such as between the PyTorch CPU variants, are not reliable. The order-of-magnitude gaps held in three full runs.
- **One small workload.** A 53,515 x 35 matrix times a vector, with 35 trainable weights. Both Blood projects target GPT training, which this does not measure.
- **Synthetic features.** They share shape, sign and target with the Pulse features and nothing else. The "top BPM within 2" column checks that variants agree. It says nothing about pulse accuracy.
- **Different entry points.** Hemera was measured through its Python wheel and BloodTorch through a native program. Hemera's step therefore includes building the graph in Python. Its native Blood API was not measured.
- **Threads.** BloodTorch operators use one thread. Hemera and Accelerate chose their own thread counts. PyTorch ran with 1 thread and with its default of 6.
- **Memory.** Resident size includes the interpreter and libraries. GPU memory used by MPS and Metal may not appear in it.
- **Moving targets.** Blood is pre-alpha with a release most days. These results hold for the pinned versions only.
- **macOS arm64 only.** Linux, Windows and NVIDIA hardware were not tested.

## Reproduce

Needs macOS on Apple Silicon with the Xcode command line tools, curl and git. [setup.sh](setup.sh) downloads the Blood compiler, uv, Python 3.15.3, the Hemera wheel and the BloodTorch source into `benchmarks/blood/.tools` (about 1.7 GB, ignored by Git). Every archive and wheel is pinned by SHA-256. Nothing is installed outside that folder.

```sh
cd benchmarks/blood
./setup.sh
.tools/venv/bin/python -m unittest -v
.tools/venv/bin/python bench.py
```

`bench.py` takes about 3 minutes and rewrites `results.json` and `RESULTS.md`. The 16 tests use synthetic data only. Seven need NumPy alone and check the fixture, the reference gradient and the minimizer. Three check that the published tables match the results. Six run each framework for 8 steps and are skipped without `.tools`.

Review the pinned third-party code before running it. The benchmark compiles and runs BloodTorch source and loads the Hemera native library.

| File | Role |
| --- | --- |
| [task.py](task.py) | Fixture generator, float64 loss, gradient, closed form and reference descent |
| [worker.py](worker.py) | One NumPy, PyTorch or Hemera variant in one process |
| [bloodtorch/main.blood](bloodtorch/main.blood) | The same loop on the BloodTorch tape |
| [bench.py](bench.py) | Builds, runs the trials, measures memory and compares with the reference |
| [report.py](report.py) | Renders `results.json` as `RESULTS.md` |

BloodTorch is MIT licensed and Hemera is Apache 2.0. Neither is copied into this repository.
