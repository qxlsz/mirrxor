"""Isolated, microphone-free jaw-kinematics spectral veto and upper-forehead fallback benchmark."""

from .veto import (
    BPM_MAX,
    BPM_MIN,
    FPS,
    WINDOW_FRAMES,
    KinematicsWindow,
    ROIWindow,
    VetoResult,
    evaluate_policy,
)

__all__ = [
    "BPM_MAX",
    "BPM_MIN",
    "FPS",
    "WINDOW_FRAMES",
    "KinematicsWindow",
    "ROIWindow",
    "VetoResult",
    "evaluate_policy",
]
