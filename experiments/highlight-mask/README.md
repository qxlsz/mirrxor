# Reference-free clipped pixel masking and exposure telemetry (synthetic study)

Standalone pure-stdlib experiment kept separate from the production MirrXor app (`mirror.py`, `browser/`). Evaluates reference-free clipped pixel masking (per-frame vs. window-persistent union masking) and exposure/mask-motion telemetry against unmasked RGB (`pos_unmasked`) and whole-window clipping rejection (`pos_window_clip_gate`) across static and moving specular glare (plus clean diffuse baseline and flicker-free underexposure) on matched synthetic pulse and no-pulse clips.

Display flicker, AC mains ripple, and screen-AE modulation are explicitly excluded from this experiment.

For the full `research-value-loop` decision record (closest alternative, decisive test, stress subgroup coverage/regression results, no-pulse false-acceptance findings, limits, and next decision), see **§4.4** in the existing brief: [experiments/skin-light/README.md](../skin-light/README.md).

## Files

- [highlight_mask.py](highlight_mask.py) — Reference-free pixel masking and exposure telemetry extractor, 2D-ROI matched pulse/no-pulse synthetic simulator, and `bench/score.py` stress subgroup runner.
- [results.json](results.json) — Deterministic aggregate report (counts, `mirrxor-bench/1` stress subgroup pulse report, matched no-pulse false-acceptance audit, and exposure telemetry; no `person_id` or `window_id` tokens).
- [test_highlight_mask.py](test_highlight_mask.py) — Unit and regression tests covering reference-free invariants, Schmitt-trigger hysteresis churn, matched pairing, display-flicker exclusion, and `bench/score.py` stress subgroup outcomes.

## Reproduce and verify

Pure Python 3.9+ standard library only, from the repository root:

```sh
python3 experiments/highlight-mask/highlight_mask.py
python3 -m unittest -v experiments/highlight-mask/test_highlight_mask.py
python3 -m unittest discover -s bench -t . -v
```
