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

Full `research-value-loop` decision record, predeclared Commit-1 hypotheses/thresholds, benchmark tables, explicit rPPG failure modes, and integration decision live in the branch breathing brief: [../respiration/README.md](../respiration/README.md) (§3d).

## Reproduce offline (pure Python stdlib, no numpy)

```sh
python3 experiments/ppg_respiration/benchmark.py
python3 -m unittest discover -s experiments/ppg_respiration -v
```

## Files

- [protocol.py](protocol.py) — Frozen Commit-1 predeclared hypotheses (H1–H6), candidate estimators, 10 scenario specs, thresholds, and prospective predictions.
- [signal_ops.py](signal_ops.py) — Pure-stdlib 4th-order zero-phase Butterworth bandpass, Goertzel Hann spectrum, linear resampling, cardiac SNR, and sub-frame parabolic peak/trough detector.
- [estimators.py](estimators.py) — POS cardiac extraction, RIIV/RIAV/RSA cues, `rppg_consensus`, `fusion_strict_veto`, `fusion_fallback_veto`, and read-only `2bd6e83` motion wrappers.
- [fixtures.py](fixtures.py) — Synthetic belt-aligned multimodal fixture generator (50 Hz belt scored via `08b9e43` `belt_adapter`, 30 fps facial RGB, 15 fps 4-ROI torso motion).
- [benchmark.py](benchmark.py) & [results.json](results.json) — Deterministic 10-scenario × 3-seed (120-trial) benchmark runner and pinned results.
- [test_ppg_respiration.py](test_ppg_respiration.py) — 13 unit and regression tests verifying DSP gates, decoy veto, flicker/low-SNR/RSA/aliasing failure modes, shared-confounder limits, and pinned determinism.

## Integration decision

**HOLD production Mac/Watch integration.** Promote `fusion_strict_veto` (offline shadow logging only, no single-cue fallback) alongside `motion_abstention_hybrid` for the local Mac + PLUX respiratory-belt feasibility gate. Zero physical cameras, participant data, external transfers, paid compute, production app edits, or locked ratchet changes were made.
