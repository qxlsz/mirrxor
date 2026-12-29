# Isolated Facial rPPG Respiration vs Optical Motion Disagreement-Veto Prototype

Pure Python 3.9+ standard library (numpy-free) offline prototype and prospective synthetic belt-aligned benchmark comparing:

- **Optical motion baselines** (read-only wrappers of frozen `2bd6e83` estimators): `optical_motion_3roi` (`motion_abstention_hybrid`) and `optical_motion_4roi` (`chest_coupled_abstention_hybrid`).
- **Facial rPPG-derived respiratory cues**:
  - `rppg_riiv`: green-channel baseline intensity variation (`0.10–0.50 Hz`).
  - `rppg_riav`: POS-extracted cardiac pulse systolic-trough amplitude modulation.
  - `rppg_rsa`: POS-extracted cardiac inter-beat interval (RSA / RIFV) modulation.
  - `rppg_consensus`: Charlton/Karlen-style 2-of-3 agreement fusion (`<= 2.0 bpm`).
- **Cross-cue disagreement-veto fusion**:
  - `fusion_strict_veto`: requires optical motion and `rppg_consensus` both valid and agreeing within `<= 2.0 bpm`.
  - `fusion_fallback_veto`: secondary ablation with single-cue fallback when one modality abstains.
- **Background spill & multi-ROI coherence strict vetoes** (extending `865f6cf` without weakening any base assertions):
  - `fusion_bg_ref_veto`: candidate-locked static background/wall ROI narrowband SNR + zero-lag face-to-background correlation check (`R, G, B, G-B, G-R`).
  - `fusion_multi_roi_veto`: 3-ROI (`forehead`, `left_cheek`, `right_cheek`) spatial phase spread, pairwise green correlation, spatial-gradient phasor ratio, and RGB chromaticity dispersion check.
  - `fusion_bg_multi_roi_strict_veto`: combined strict veto enforcing both checks on top of `fusion_strict_veto`.

Full `research-value-loop` decision records, predeclared Commit-1 hypotheses/thresholds, benchmark tables, explicit failure modes/identifiability limits, and integration decisions live in the branch breathing brief: [../respiration/README.md](../respiration/README.md) (§3d & §3e).

## Reproduce offline (pure Python stdlib, no numpy)

```sh
python3 experiments/ppg_respiration/benchmark.py
python3 experiments/ppg_respiration/bg_veto_benchmark.py
python3 -m unittest discover -s experiments/ppg_respiration -v
```

## Files

- [protocol.py](protocol.py) — Frozen `865f6cf` Commit-1 predeclared hypotheses (H1–H6), candidate estimators, 10 scenario specs, thresholds, and prospective predictions.
- [signal_ops.py](signal_ops.py) — Pure-stdlib 4th-order zero-phase Butterworth bandpass, Goertzel Hann spectrum, linear resampling, cardiac SNR, and sub-frame parabolic peak/trough detector.
- [estimators.py](estimators.py) — POS cardiac extraction, RIIV/RIAV/RSA cues, `rppg_consensus`, `fusion_strict_veto`, `fusion_fallback_veto`, and read-only `2bd6e83` motion wrappers.
- [fixtures.py](fixtures.py) — Synthetic belt-aligned multimodal fixture generator (50 Hz belt scored via `08b9e43` `belt_adapter`, 30 fps facial RGB, 15 fps 4-ROI torso motion).
- [benchmark.py](benchmark.py) & [results.json](results.json) — Deterministic 10-scenario × 3-seed (120-trial) base benchmark runner and pinned results.
- [test_ppg_respiration.py](test_ppg_respiration.py) — 13 base unit and regression tests (untouched).
- [bg_veto_protocol.py](bg_veto_protocol.py) — Frozen Commit-1 predeclared hypotheses (BG-H1–BG-H5), 7 estimators, 11 scenarios (132 new trials; 252 combined), thresholds, and prospective predictions.
- [bg_veto_estimators.py](bg_veto_estimators.py) — Pure-stdlib background/wall spill reference veto, 3-ROI spatial phase & specular-gradient coherence check, and combined strict veto.
- [bg_veto_fixtures.py](bg_veto_fixtures.py) — Synthetic 3-ROI face + static/spilled background wall fixture generator (0%/2%/10%/30% spill, static uneven lighting + sway, dim/bright walls, low-SNR, torso/shrug decoys).
- [bg_veto_benchmark.py](bg_veto_benchmark.py) & [bg_veto_results.json](bg_veto_results.json) — Deterministic 11-scenario × 3-seed (132-trial) extended benchmark runner and pinned results.
- [test_bg_veto.py](test_bg_veto.py) — 11 unit and regression tests covering protocol schema, unusable/corrupt ROI guards, clean brightness invariance, off-frequency achromatic flicker, spill dose-response, both static-uneven sway subtypes, zero-regression safety, and pinned determinism.

## Integration decision

**HOLD production Mac/Watch integration.** Promote `fusion_bg_multi_roi_strict_veto` (offline shadow logging only, with a static background wall ROI + 3 facial sub-ROIs, strictly no single-cue fallback) over `fusion_strict_veto` alongside `motion_abstention_hybrid` for the local Mac + PLUX respiratory-belt feasibility gate. Closes shared sway-chromatic FAR from `83.3–91.7% -> 0.0%` at `2%–30%` background spill and static uneven lighting + sway from `91.7% -> 0.0%`, while preserving `100%` clean `8–24 bpm` coverage (`0.022–0.034 bpm` MAE) and `0.0%` torso/shrug decoy FAR at `+16.22 ms` overall (`+23.79 ms` active) runtime overhead. Exact camera-only identifiability limit remains at `0%` background spill + spatially uniform face-only illumination + sway (`100%` FAR). Zero physical cameras, participant data, external transfers, paid compute, production app edits, or locked ratchet changes were made.
