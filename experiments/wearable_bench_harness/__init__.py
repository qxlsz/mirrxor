"""End-to-end MirrXor wearable bench session replay harness.

Zero-external-dependency Python stdlib + Node ESM harness orchestrating:
  1. Apple Watch Shortcut payload validation & <= 5 s phone clock-skew gate
  2. Read-only Node bridge to webapp/public/ble_hr_parser.mjs & rr_hrv_engine.mjs
  3. Read-only python3 -m bench compression-check preflight guard
  4. ref_source-aware Lag-Alignment v3 pairing (apple_watch_workout vs ble_chest_strap)
  5. Read-only python3 -m bench validate, change-gates & fairness-gates evaluation
  6. Deterministic JSON + Markdown Device Bench Readiness Report rendering
"""

from __future__ import annotations

HARNESS_SCHEMA = "mirrxor-wearable-bench-report/1"
SESSION_SCHEMA = "mirrxor-wearable-bench-session/1"

__all__ = [
    "HARNESS_SCHEMA",
    "SESSION_SCHEMA",
]
