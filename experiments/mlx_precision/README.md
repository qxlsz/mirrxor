# Offline MLX Numerical Precision, Edge-Case Safety, and Long-Run Stability

Isolated offline benchmark and regression suite for MirrXor's Mac pulse ranker
inference path (`(139, 35) @ (35,) * tilt`). Leaves production `mac_app/` and
`macpulse/` completely untouched and uses deterministic synthetic weights and
synthetic inputs only (no private model weights, no cameras, no network).

## Artifacts

- [`PLAN.md`](PLAN.md) & [`protocol.py`](protocol.py): Pre-registered hypotheses,
  4-backend × 2-format × 2-regime matrix, pass/fail thresholds, and directional
  predictions (locked in the first commit before running benchmarks;
  `protocol_sha256 = 637a7e4f53d946ee16ad0f8bafa9593b187d3204f8cf4952f790d8deba7c9e35`).
- [`fixtures.py`](fixtures.py): Canonical synthetic fixtures (`.safetensors` and
  GGUF v3 from `macpulse/fixtures.py`) plus isolated deterministic 35-element
  `dense_signed` synthetic fixtures with disjoint non-production architecture
  (`mirrxor_pulse_precision_dense_fixture`) and SHA-256 digests, 360-window
  parity corpus, and 64-window long-run feature bank.
- [`runner.py`](runner.py): Offline benchmark runner across `cpu_float32`
  (reference), `metal_float32`, `metal_float16`, and `metal_bfloat16` for
  parity (360 windows × 2 formats × 2 regimes), long-run sequential stability
  (2,400 consecutive evals × `none` vs. `periodic_250` cache clearing), and all
  5 adversarial input categories.
- [`test_mlx_precision.py`](test_mlx_precision.py): Order-independent offline
  regression unit tests (11 tests).
- [`results.json`](results.json): Full machine-readable benchmark output from
  Apple M5 Max (`applegpu_g17s`, macOS 27.3, Python 3.12.16, MLX 0.33.0,
  NumPy 2.6.0).

## Reproduce Offline

```sh
# Run the full pre-registered benchmark (~16 s on Apple Silicon)
<venv>/bin/python -m experiments.mlx_precision.runner --output experiments/mlx_precision/results.json

# Run offline regression tests in forward and reverse module order
<venv>/bin/python -m unittest experiments.mlx_precision.test_mlx_precision macpulse.test_fixtures mac_app.test_preflight mac_app.test_camera_status mac_app.test_portability mac_app.test_offline calibration.test_baseline calibration.test_personal calibration.test_consent
<venv>/bin/python -m unittest calibration.test_consent calibration.test_personal calibration.test_baseline mac_app.test_offline mac_app.test_portability mac_app.test_camera_status mac_app.test_preflight macpulse.test_fixtures experiments.mlx_precision.test_mlx_precision
```

Full decision record, measured tables, limits, and Apple Silicon dtype/fallback
guardrail recommendations are recorded in
[`docs/mac-camera-preflight.md`](../../docs/mac-camera-preflight.md#offline-mlx-numerical-precision-edge-case-safety-and-long-run-stability-record).
