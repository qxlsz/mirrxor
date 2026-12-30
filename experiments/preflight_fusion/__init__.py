"""Isolated pure-stdlib composite preflight fusion benchmark for MirrXor.

Combines four locked signal-protection prototypes:
  1. Multi-ROI 7-tile soft quality weighting + LOO consensus (9683594)
  2. Row-aligned LED PWM flicker veto Rules V1-V4 (923f375, UNIFIED_FLOOR_CONFIG)
  3. Fairness-calibrated screen-glow & low-CRI Capture Gates CG1-CG6 + detect_awb_step (2746812)
  4. Microphone-free jaw-kinematics spectral veto P0 + upper-forehead fallback P1 (1b43878)
"""

from __future__ import annotations

__all__ = ["dsp", "simulator", "pipeline", "run_benchmark"]
