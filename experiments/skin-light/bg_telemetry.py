"""Reference-free background illumination telemetry prototype for MirrXor.

Pure Python 3.9+ standard-library module (no third-party packages, no cameras,
no participant data). Extends the synthetic optical-physics framework in
experiments/skin-light/sim_skin_light.py with paired synthetic skin and
multi-patch background ROIs to evaluate:

1. Separation of true physiological pulse from aliased AC/PWM LED flicker and
   laptop display luminance/chromatic variation across realistic UVC frame
   rates (24.0 to 30.0 fps, including VFR droop chirps).
2. Coincident-frequency identifiability (when aliased LED or display frequency
   matches or sits within the 20 s Rayleigh resolution of true heart rate),
   paired with zero-pulse mannequin decoy controls.
3. Rolling-shutter phase-lag robustness (zero-lag vs in-phase + quadrature
   Hilbert background subspace orthogonalization).
4. Quantitative comparison against existing MirrXor guards (mirror.py p95
   frame-diff motion guard, browser/site/app.js motion/luma guard, and Trial 3
   face-only illumination modulation guard), explicitly measuring lost true
   positives, gained true positives, silent >10 BPM failures, and decoy false
   positives.
5. Explicit failure-limit probes (localized single-side background distractor
   and uncoupled face-only display illumination).
"""
from __future__ import annotations

import cmath
import json
import math
from pathlib import Path
import random
import statistics
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from bench import schema as bench_schema  # noqa: E402
from bench import score as bench_score  # noqa: E402
import sim_skin_light as sl  # noqa: E402

WINDOW_S = sl.WINDOW_S
TARGET_FPS = sl.TARGET_FPS
SAMPLES = sl.SAMPLES  # 600 frames at 30 Hz
POS_WIN = sl.POS_WIN  # 48 frames (1.6 s)
BPM_MIN = sl.BPM_MIN  # 42
BPM_MAX = sl.BPM_MAX  # 180
QUALITY_MIN = sl.QUALITY_MIN  # 0.18
AMP_MIN = sl.AMP_MIN  # 1e-4

TONES = ("mst_1_3", "mst_4_7", "mst_8_10")

# Default matte neutral wall albedos for 4 spatial background patches:
# Row 0 (upper wall, shifted vertical rolling-shutter row): top-left, top-right.
# Row 1 (face-level wall flanking head): mid-left, mid-right.
BG_PATCH_ALBEDOS = (
    (0.49, 0.47, 0.44),
    (0.47, 0.46, 0.43),
    (0.45, 0.43, 0.40),
    (0.46, 0.44, 0.41),
)
BG_ROW_PAIRS = ((0, 1), (2, 3))

# Telemetry and gating thresholds (reference-free, fixed prior to evaluation).
BG_VALID_MIN_DN = 20.0
BG_VALID_MAX_DN = 246.0
BG_VALID_MAX_CLIP = 0.08
BG_ACTIVE_RMS_MIN = 0.0028
BG_DISTRACTOR_RMS_MIN = 0.0085
BG_PEAK_SNR_MIN = 7.5
BG_LOCAL_SNR_MIN = 6.0
BG_COH_GATE_MIN = 0.60
BG_PAIR_AGREE_MIN = 0.45
COINCIDENT_TOL_BPM = 4
HARMONIC_TOL_BPM = 6
POST_CANCEL_QUALITY_MIN = 0.24
RIDGE_LAMBDA = 1e-6

# Comprehensive scenario suite spanning clean baselines, non-cardiac aliases,
# in-band aliased LED/PWM across frame rates, VFR chirp, display swings/steps,
# coincident pulse frequencies, zero-pulse decoys, and physical failure limits.
SCENARIOS = {
    "clean_diffuse_30fps": {
        "group": "clean",
        "description": "Steady 300 lux diffuse light at 30.0 fps",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 1.0,
        "illuminant_rgb": (1.00, 1.00, 0.98),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.00035,
    },
    "clean_diffuse_24fps": {
        "group": "clean",
        "description": "Steady 300 lux diffuse light at 24.0 fps low-rate webcam",
        "fps_actual": 24.0,
        "fps_drift": 0.0,
        "exposure_scale": 1.0,
        "illuminant_rgb": (1.00, 1.00, 0.98),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.00035,
    },
    "led120_30fps_dc_alias": {
        "group": "benign_noncardiac",
        "description": "120 Hz LED at exact 30.0 fps aliases to 0.0 Hz DC (no cardiac confound)",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 0.92,
        "illuminant_rgb": (1.02, 0.99, 0.92),
        "led_hz": 120.0,
        "led_depth": 0.065,
        "led_rgb": (1.15, 0.96, 0.55),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.1,
        "read_noise_lin": 0.0004,
    },
    "led120_29fps_oob_alias": {
        "group": "benign_noncardiac",
        "description": "120 Hz LED at 29.0 fps aliases to 4.00 Hz / 240 BPM (outside 42-180 BPM band)",
        "fps_actual": 29.0,
        "fps_drift": 0.0,
        "exposure_scale": 0.92,
        "illuminant_rgb": (1.02, 0.99, 0.92),
        "led_hz": 120.0,
        "led_depth": 0.065,
        "led_rgb": (1.15, 0.96, 0.55),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.1,
        "read_noise_lin": 0.0004,
    },
    "bg_distractor_one_side": {
        "group": "benign_noncardiac",
        "description": "Clean steady face lighting with localized 90 BPM flicker on 1 of 4 background patches",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 1.0,
        "illuminant_rgb": (1.00, 1.00, 0.98),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": 0,
        "distractor_hz": 1.50,
        "distractor_depth": 0.14,
        "ae_gain_boost": 1.0,
        "read_noise_lin": 0.00035,
    },
    "led120_29_6fps_96bpm": {
        "group": "inband_noncoincident",
        "description": "Mixed warm 120 Hz LED + screen at 29.6 fps droop aliases to 1.60 Hz / 96.0 BPM",
        "fps_actual": 29.6,
        "fps_drift": 0.0,
        "exposure_scale": 0.90,
        "illuminant_rgb": (1.02, 0.99, 0.92),
        "led_hz": 120.0,
        "led_depth": 0.065,
        "led_rgb": (1.15, 0.96, 0.55),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "led120_phosphor_96bpm": {
        "group": "inband_noncoincident",
        "description": "Green-peaked phosphor 120 Hz LED at 29.6 fps (POS-amplified 96.0 BPM hijack)",
        "fps_actual": 29.6,
        "fps_drift": 0.0,
        "exposure_scale": 0.90,
        "illuminant_rgb": (0.98, 1.02, 0.98),
        "led_hz": 120.0,
        "led_depth": 0.065,
        "led_rgb": (0.80, 1.24, 0.84),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "led100_24_5fps_120bpm": {
        "group": "inband_noncoincident",
        "description": "50 Hz mains / 100 Hz LED at 24.5 fps aliases to 2.00 Hz / 120.0 BPM",
        "fps_actual": 24.5,
        "fps_drift": 0.0,
        "exposure_scale": 0.90,
        "illuminant_rgb": (1.02, 0.99, 0.92),
        "led_hz": 100.0,
        "led_depth": 0.065,
        "led_rgb": (1.15, 0.96, 0.55),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "pwm240_29_85fps_72bpm": {
        "group": "inband_noncoincident",
        "description": "240 Hz PWM LED at 29.85 fps aliases to 1.20 Hz / 72.0 BPM (non-coincident HRs)",
        "fps_actual": 29.85,
        "fps_drift": 0.0,
        "exposure_scale": 0.90,
        "illuminant_rgb": (1.01, 0.99, 0.94),
        "led_hz": 240.0,
        "led_depth": 0.060,
        "led_rgb": (1.12, 0.97, 0.60),
        "led_bg_coupling": 0.90,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "led120_vfr_chirp": {
        "group": "inband_noncoincident",
        "description": "120 Hz LED under 29.55->29.75 fps VFR droop (aliases across 108->60 BPM chirp)",
        "fps_actual": 29.55,
        "fps_drift": 0.20,
        "exposure_scale": 0.90,
        "illuminant_rgb": (1.02, 0.99, 0.92),
        "led_hz": 120.0,
        "led_depth": 0.065,
        "led_rgb": (1.15, 0.96, 0.55),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "display_shared_69bpm": {
        "group": "inband_noncoincident",
        "description": "Smooth 1.15 Hz / 69.0 BPM cool display swing with 28% background wall spill",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 0.84,
        "illuminant_rgb": (0.94, 0.99, 1.08),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 1.15,
        "display_depth": 0.050,
        "display_rgb": (0.72, 0.95, 1.32),
        "display_bg_coupling": 0.28,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.4,
        "read_noise_lin": 0.00048,
    },
    "display_flash_steps": {
        "group": "inband_noncoincident",
        "description": "Quasi-periodic 1.35 Hz / 81.0 BPM rounded UI/slide display flashes with 30% spill",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 0.84,
        "illuminant_rgb": (0.94, 0.99, 1.08),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 1.35,
        "display_depth": 0.055,
        "display_rgb": (0.75, 0.96, 1.30),
        "display_bg_coupling": 0.30,
        "display_waveform": "rounded_step",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.4,
        "read_noise_lin": 0.00048,
    },
    "coincident_led120_72bpm": {
        "group": "coincident",
        "description": "Coincident 72.0 BPM true pulse + green-peaked 120 Hz LED at 29.7 fps (72.0 BPM)",
        "fps_actual": 29.7,
        "fps_drift": 0.0,
        "exposure_scale": 0.90,
        "illuminant_rgb": (0.98, 1.02, 0.98),
        "led_hz": 120.0,
        "led_depth": 0.065,
        "led_rgb": (0.80, 1.24, 0.84),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": 72.0,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "coincident_display_72bpm": {
        "group": "coincident",
        "description": "Coincident 72.0 BPM true pulse + 1.20 Hz / 72.0 BPM shared display swing",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 0.84,
        "illuminant_rgb": (0.94, 0.99, 1.08),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 1.20,
        "display_depth": 0.050,
        "display_rgb": (0.72, 0.95, 1.32),
        "display_bg_coupling": 0.28,
        "display_waveform": "sine",
        "coincident_bpm": 72.0,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.4,
        "read_noise_lin": 0.00048,
    },
    "decoy_zero_pulse_led_72bpm": {
        "group": "zero_pulse_decoy",
        "description": "Zero-pulse mannequin + green-peaked 120 Hz LED at 29.7 fps (72.0 BPM hijack control)",
        "fps_actual": 29.7,
        "fps_drift": 0.0,
        "exposure_scale": 0.90,
        "illuminant_rgb": (0.98, 1.02, 0.98),
        "led_hz": 120.0,
        "led_depth": 0.065,
        "led_rgb": (0.80, 1.24, 0.84),
        "led_bg_coupling": 0.95,
        "display_hz": 0.0,
        "display_depth": 0.0,
        "display_rgb": (0.0, 0.0, 0.0),
        "display_bg_coupling": 0.30,
        "display_waveform": "sine",
        "coincident_bpm": 72.0,
        "pulse_enabled": False,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.2,
        "read_noise_lin": 0.00045,
    },
    "decoy_zero_pulse_display_69bpm": {
        "group": "zero_pulse_decoy",
        "description": "Zero-pulse mannequin + 1.15 Hz / 69.0 BPM shared display swing only",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 0.84,
        "illuminant_rgb": (0.94, 0.99, 1.08),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 1.15,
        "display_depth": 0.050,
        "display_rgb": (0.72, 0.95, 1.32),
        "display_bg_coupling": 0.28,
        "display_waveform": "sine",
        "coincident_bpm": 69.0,
        "pulse_enabled": False,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.4,
        "read_noise_lin": 0.00048,
    },
    "display_face_only_limit": {
        "group": "physical_limit",
        "description": "Failure limit: 69 BPM display hits face but distant/dark wall sees only 2% spill",
        "fps_actual": 30.0,
        "fps_drift": 0.0,
        "exposure_scale": 0.84,
        "illuminant_rgb": (0.94, 0.99, 1.08),
        "led_hz": 0.0,
        "led_depth": 0.0,
        "led_rgb": (0.0, 0.0, 0.0),
        "led_bg_coupling": 0.95,
        "display_hz": 1.15,
        "display_depth": 0.050,
        "display_rgb": (0.72, 0.95, 1.32),
        "display_bg_coupling": 0.02,
        "display_waveform": "sine",
        "coincident_bpm": None,
        "pulse_enabled": True,
        "distractor_patch": None,
        "distractor_hz": 0.0,
        "distractor_depth": 0.0,
        "ae_gain_boost": 1.4,
        "read_noise_lin": 0.00048,
    },
}


# ---------------------------------------------------------------------------
# Pure-stdlib DSP helpers: radix-2 FFT, Hilbert quadrature, Welch MSC, ridge OLS
# ---------------------------------------------------------------------------

def _fft_radix2(seq: list[complex], inverse: bool = False) -> list[complex]:
    """Iterative Cooley-Tukey radix-2 FFT (power-of-two length)."""
    n = len(seq)
    out = list(seq)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            out[i], out[j] = out[j], out[i]
    length = 2
    sign = 1.0 if inverse else -1.0
    while length <= n:
        half = length // 2
        angle = sign * 2.0 * math.pi / length
        wlen = complex(math.cos(angle), math.sin(angle))
        for start in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(half):
                u = out[start + k]
                v = out[start + k + half] * w
                out[start + k] = u + v
                out[start + k + half] = u - v
                w *= wlen
        length <<= 1
    if inverse:
        inv_n = 1.0 / n
        return [z * inv_n for z in out]
    return out


def hilbert_quadrature(x: list[float]) -> list[float]:
    """Return the 90-degree phase-shifted Hilbert quadrature of a real signal.

    Uses even-symmetric mirror padding to a 1024-point radix-2 analytic FFT so
    there are no boundary jump transients (Gibbs ringing) at window edges.
    """
    n = len(x)
    n_fft = 1
    while n_fft < n + 256:
        n_fft <<= 1
    pad_l = (n_fft - n) // 2
    pad_r = n_fft - n - pad_l
    left = [x[(pad_l - 1 - i) % n] for i in range(pad_l)]
    right = [x[n - 1 - (i % n)] for i in range(pad_r)]
    ext = left + list(x) + right
    m = math.fsum(ext) / n_fft
    buf = [complex(v - m, 0.0) for v in ext]
    spec = _fft_radix2(buf, inverse=False)
    half = n_fft // 2
    # Analytic multiplier: 1 at DC/Nyquist, 2 for positive freqs, 0 for negative.
    for k in range(1, half):
        spec[k] *= 2.0
    for k in range(half + 1, n_fft):
        spec[k] = 0.0j
    analytic = _fft_radix2(spec, inverse=True)
    return [analytic[pad_l + i].imag for i in range(n)]


def detrend_sliding(x: list[float], win: int = POS_WIN) -> list[float]:
    """Remove local sliding mean (matches POS 1.6 s high-pass band)."""
    n = len(x)
    half = win // 2
    prefix = [0.0] * (n + 1)
    acc = 0.0
    for i, v in enumerate(x):
        acc += v
        prefix[i + 1] = acc
    out = [0.0] * n
    for i in range(n):
        lo = 0 if i < half else i - half
        hi = n if i + half + 1 > n else i + half + 1
        out[i] = x[i] - (prefix[hi] - prefix[lo]) / (hi - lo)
    return out


def _corr(a: list[float], b: list[float]) -> float:
    n = len(a)
    ma = math.fsum(a) / n
    mb = math.fsum(b) / n
    num = math.fsum((a[i] - ma) * (b[i] - mb) for i in range(n))
    da = math.sqrt(math.fsum((a[i] - ma) ** 2 for i in range(n)))
    db = math.sqrt(math.fsum((b[i] - mb) ** 2 for i in range(n)))
    if da < 1e-12 or db < 1e-12:
        return 0.0
    return num / (da * db)


def _solve_linear_system(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting for small dense systems."""
    m = len(b)
    mat = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(m):
        pivot = max(range(col, m), key=lambda r: abs(mat[r][col]))
        if abs(mat[pivot][col]) < 1e-15:
            return [0.0] * m
        if pivot != col:
            mat[col], mat[pivot] = mat[pivot], mat[col]
        diag = mat[col][col]
        for r in range(col + 1, m):
            factor = mat[r][col] / diag
            if factor == 0.0:
                continue
            for c in range(col, m + 1):
                mat[r][c] -= factor * mat[col][c]
    sol = [0.0] * m
    for r in range(m - 1, -1, -1):
        rhs = mat[r][m] - math.fsum(mat[r][c] * sol[c] for c in range(r + 1, m))
        sol[r] = rhs / mat[r][r]
    return sol


def ridge_project_out(
    target: list[float],
    basis: list[list[float]],
    lam: float = RIDGE_LAMBDA,
) -> tuple[list[float], float]:
    """Subtract ridge-regularized OLS projection of target onto basis columns.

    Returns (residual, r_squared_removed).
    """
    n = len(target)
    p = len(basis)
    if p == 0:
        return list(target), 0.0
    t_mean = math.fsum(target) / n
    y = [v - t_mean for v in target]
    y_energy = math.fsum(v * v for v in y)
    if y_energy < 1e-18:
        return list(target), 0.0

    # Normalize basis column scales for numerical stability.
    cols = []
    for col in basis:
        cm = math.fsum(col) / n
        centered = [v - cm for v in col]
        rms = math.sqrt(math.fsum(v * v for v in centered) / n)
        if rms > 1e-9:
            inv_rms = 1.0 / rms
            cols.append([v * inv_rms for v in centered])
    k = len(cols)
    if k == 0:
        return list(target), 0.0

    # Normal equations: (X^T X / n + lam I) w = X^T y / n
    inv_n = 1.0 / n
    gram = [[0.0] * k for _ in range(k)]
    rhs = [0.0] * k
    for i in range(k):
        ci = cols[i]
        rhs[i] = math.fsum(ci[t] * y[t] for t in range(n)) * inv_n
        for j in range(i, k):
            cj = cols[j]
            val = math.fsum(ci[t] * cj[t] for t in range(n)) * inv_n
            gram[i][j] = val
            gram[j][i] = val
        gram[i][i] += lam

    w = _solve_linear_system(gram, rhs)
    resid = [0.0] * n
    for t in range(n):
        pred = math.fsum(w[i] * cols[i][t] for i in range(k))
        resid[t] = target[t] - pred
    res_energy = math.fsum((resid[t] - t_mean) ** 2 for t in range(n))
    r2 = max(0.0, min(1.0, 1.0 - res_energy / y_energy))
    return resid, r2


# Fast LUT for IEC 61966-2-1 linear -> 8-bit sRGB (exact to <=1 LSB across [0, 1]).
_SRGB_LUT_N = 8192
_SRGB_LUT = [sl.linear_to_srgb_u8(i / _SRGB_LUT_N) for i in range(_SRGB_LUT_N + 1)]


def _fast_linear_to_srgb_u8(val: float) -> int:
    if val <= 0.0:
        return 0
    if val >= 1.0:
        return 255
    return _SRGB_LUT[int(val * _SRGB_LUT_N + 0.5)]


# Precomputed Hann window and Welch FFT settings for 240-sample segments
# (8 s at 30 Hz, 5 overlapping segments covering 600 samples).
_WELCH_LEN = 240
_WELCH_STARTS = (0, 90, 180, 270, 360)
_WELCH_HANN = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (_WELCH_LEN - 1)) for i in range(_WELCH_LEN)]
_WELCH_FFT_N = 512  # 30 Hz / 512 = 0.0586 Hz (3.52 BPM raw bin, interpolated to 1 BPM)
_BG_FFT_N = 1024  # 30 Hz / 1024 = 0.0293 Hz (1.76 BPM raw bin, interpolated to 1 BPM)


def _cardiac_spectrum_fft(wave: list[float]) -> tuple[list[float], int, float]:
    """Fast 1024-point Hann cardiac spectrum on [42..180] BPM for background telemetry."""
    n = len(wave)
    m = math.fsum(wave) / n
    buf = [complex((wave[i] - m) * sl._HANN[i], 0.0) for i in range(n)] + [0.0j] * (_BG_FFT_N - n)
    spec = _fft_radix2(buf, inverse=False)
    powers = []
    scale = TARGET_FPS / _BG_FFT_N
    inv_scale = 1.0 / (60.0 * scale)
    for bpm in range(BPM_MIN, BPM_MAX + 1):
        kf = bpm * inv_scale
        k0 = int(kf)
        frac = kf - k0
        z0 = spec[k0]
        z1 = spec[k0 + 1]
        p0 = z0.real * z0.real + z0.imag * z0.imag
        p1 = z1.real * z1.real + z1.imag * z1.imag
        powers.append(p0 * (1.0 - frac) + p1 * frac)
    total = max(1e-14, math.fsum(powers))
    norm = [p / total for p in powers]
    peak_7 = max(math.fsum(norm[i : i + 7]) for i in range(len(norm) - 6))
    best_idx = max(range(len(powers)), key=powers.__getitem__)
    return powers, BPM_MIN + best_idx, peak_7


def cardiac_spectrum_exact(wave: list[float]) -> tuple[list[float], int, float, float]:
    """Return (powers_42_to_180, peak_bpm, quality_7bin, amp) matching mirror.py."""
    n = len(wave)
    m = math.fsum(wave) / n
    amp = math.sqrt(math.fsum((v - m) ** 2 for v in wave) / n)
    x = [(wave[i] - m) * sl._HANN[i] for i in range(n)]
    powers = []
    for coeff, cos_w, sin_w in sl._GOERTZEL:
        s_prev = 0.0
        s_prev2 = 0.0
        for sample in x:
            s = sample + coeff * s_prev - s_prev2
            s_prev2 = s_prev
            s_prev = s
        re = s_prev - s_prev2 * cos_w
        im = s_prev2 * sin_w
        powers.append(re * re + im * im)
    total = max(1e-14, math.fsum(powers))
    norm = [p / total for p in powers]
    peak_7 = max(math.fsum(norm[i : i + 7]) for i in range(len(norm) - 6))
    best_idx = max(range(len(powers)), key=powers.__getitem__)
    return powers, BPM_MIN + best_idx, peak_7, amp


def _welch_segment_ffts(x: list[float]) -> list[list[complex]]:
    n_fft = _WELCH_FFT_N
    k_max = int(math.ceil((BPM_MAX / 60.0) * n_fft / TARGET_FPS)) + 2
    segs = []
    for start in _WELCH_STARTS:
        sx = x[start : start + _WELCH_LEN]
        mx = math.fsum(sx) / _WELCH_LEN
        bx = [complex((sx[i] - mx) * _WELCH_HANN[i], 0.0) for i in range(_WELCH_LEN)] + [0.0j] * (
            n_fft - _WELCH_LEN
        )
        segs.append(_fft_radix2(bx, inverse=False)[: k_max + 1])
    return segs


def _welch_coherence_from_ffts(
    segs_x: list[list[complex]],
    segs_y: list[list[complex]],
) -> tuple[list[float], list[float], list[float]]:
    n_fft = _WELCH_FFT_N
    k_min = int(math.floor((BPM_MIN / 60.0) * n_fft / TARGET_FPS))
    k_max = int(math.ceil((BPM_MAX / 60.0) * n_fft / TARGET_FPS)) + 1
    sxx = [0.0] * (k_max + 1)
    syy = [0.0] * (k_max + 1)
    sxy = [0.0j] * (k_max + 1)

    for fx, fy in zip(segs_x, segs_y):
        for k in range(k_min, k_max + 1):
            zx = fx[k]
            zy = fy[k]
            sxx[k] += (zx.real * zx.real) + (zx.imag * zx.imag)
            syy[k] += (zy.real * zy.real) + (zy.imag * zy.imag)
            sxy[k] += zx * zy.conjugate()

    msc_bpm = []
    px_bpm = []
    py_bpm = []
    for bpm in range(BPM_MIN, BPM_MAX + 1):
        kf = (bpm / 60.0) * n_fft / TARGET_FPS
        k0 = int(kf)
        frac = kf - k0
        k1 = min(k_max, k0 + 1)
        px = sxx[k0] * (1.0 - frac) + sxx[k1] * frac
        py = syy[k0] * (1.0 - frac) + syy[k1] * frac
        pxy = sxy[k0] * (1.0 - frac) + sxy[k1] * frac
        denom = px * py
        msc = ((pxy.real * pxy.real) + (pxy.imag * pxy.imag)) / denom if denom > 1e-24 else 0.0
        msc_bpm.append(min(1.0, max(0.0, msc)))
        px_bpm.append(px)
        py_bpm.append(py)
    return msc_bpm, px_bpm, py_bpm


def welch_coherence_cardiac(
    x: list[float],
    y: list[float],
) -> tuple[list[float], list[float], list[float]]:
    """Compute Welch magnitude-squared coherence MSC(bpm) on [42..180] BPM.

    Uses 5 overlapping 8 s Hann-windowed segments zero-padded to 512-point FFT,
    then interpolates auto/cross spectra to integer BPM bins 42..180.
    Invariant to constant phase shifts (e.g., rolling-shutter row lag).
    """
    return _welch_coherence_from_ffts(_welch_segment_ffts(x), _welch_segment_ffts(y))


# ---------------------------------------------------------------------------
# Synthetic Skin + Multi-Patch Background Scene Simulator
# ---------------------------------------------------------------------------

def _display_wave(waveform: str, hz: float, t: float, phase: float) -> float:
    if hz <= 0.0:
        return 0.0
    ang = 2.0 * math.pi * hz * t + phase
    if waveform == "rounded_step":
        # Smooth UI/slide transition with odd harmonics (realistic browser scroll/flash).
        return math.tanh(2.4 * math.sin(ang))
    return math.sin(ang)


def simulate_scene_window(
    tone_key: str,
    scenario_key: str,
    true_bpm: float,
    rng: random.Random,
    rolling_shutter_phase_rad: float | None = None,
    override_params: dict | None = None,
    roi_patches: int = 4,
) -> dict:
    """Simulate paired synthetic skin ROI + 4 spatial background patches.

    Models dichromatic skin reflection, melanin-dependent diffuse reflectance,
    overhead AC/PWM LED flicker (with rolling-shutter row phase offset between
    upper background row and face row), display luminance/chromatic spill onto
    background, optional VFR frame-rate drift, localized single-patch background
    distractors, and 8-bit sRGB camera quantization with shot + read noise.
    """
    tone = sl.TONE_BANDS[tone_key]
    sc = dict(SCENARIOS[scenario_key])
    if override_params:
        sc.update(override_params)

    fps0 = sc["fps_actual"]
    fps_drift = sc["fps_drift"]
    hr_hz = true_bpm / 60.0
    pulse_phase = rng.uniform(0.0, 2.0 * math.pi)
    led_phase = rng.uniform(0.0, 2.0 * math.pi)
    disp_phase = rng.uniform(0.0, 2.0 * math.pi)
    distractor_phase = rng.uniform(0.0, 2.0 * math.pi)

    # Rolling-shutter phase shift for high-frequency LED flicker between the
    # upper background row (patches 0, 1) and the face row; mid background row
    # (patches 2, 3) shares roughly the face row (small offset) unless forced.
    if rolling_shutter_phase_rad is None:
        rs_upper = rng.uniform(0.0, 2.0 * math.pi)
        rs_mid = rng.uniform(-0.35, 0.35)
    else:
        rs_upper = rolling_shutter_phase_rad
        rs_mid = rolling_shutter_phase_rad

    # Generate frame timestamps (supports both constant fps and linear VFR drift).
    times = [0.0]
    t = 0.0
    while t < WINDOW_S + 0.15:
        frac = min(1.0, max(0.0, t / WINDOW_S))
        fps_now = max(12.0, fps0 + fps_drift * frac)
        t += 1.0 / fps_now
        times.append(t)

    albedo_jitter = rng.uniform(0.92, 1.08)
    pulse_jitter = rng.uniform(0.85, 1.15)
    spec_cutoff = max(1, roi_patches // 4)
    patch_spec_weights = [2.4 if p < spec_cutoff else 0.72 for p in range(roi_patches)]
    bg_albedo_jitters = [rng.uniform(0.94, 1.06) for _ in range(len(BG_PATCH_ALBEDOS))]

    skin_u8_means = []
    bg_u8_patches = [[] for _ in range(len(BG_PATCH_ALBEDOS))]
    clipped_skin = 0
    underexp_skin = 0
    total_skin = 0
    bg_clipped = [0] * len(BG_PATCH_ALBEDOS)
    bg_total = [0] * len(BG_PATCH_ALBEDOS)

    pulse_enabled = sc["pulse_enabled"]
    led_hz = sc["led_hz"]
    led_depth = sc["led_depth"]
    led_rgb = sc["led_rgb"]
    led_bg_coupling = sc["led_bg_coupling"]
    disp_hz = sc["display_hz"]
    disp_depth = sc["display_depth"]
    disp_rgb = sc["display_rgb"]
    disp_bg_coupling = sc["display_bg_coupling"]
    disp_waveform = sc["display_waveform"]
    illum_base = sc["illuminant_rgb"]
    exp_scale = sc["exposure_scale"]
    ae_boost = sc["ae_gain_boost"]
    read_noise = sc["read_noise_lin"] * ae_boost
    distractor_patch = sc["distractor_patch"]
    distractor_hz = sc["distractor_hz"]
    distractor_depth = sc["distractor_depth"]

    two_pi = 2.0 * math.pi
    diffuse_rgb = tone["diffuse_rgb"]
    pulse_ac = tone["pulse_ac_dc"]
    spec_base = tone["specular_base"]

    for t_now in times:
        if pulse_enabled:
            p_val = math.sin(two_pi * hr_hz * t_now + pulse_phase) + 0.25 * math.sin(
                2.0 * two_pi * hr_hz * t_now + 2.0 * pulse_phase + 0.5
            )
        else:
            p_val = 0.0

        f_skin = led_depth * math.sin(two_pi * led_hz * t_now + led_phase) if led_hz > 0.0 else 0.0
        s_skin = disp_depth * _display_wave(disp_waveform, disp_hz, t_now, disp_phase)

        # Skin ROI (averaged across spatial sub-patches with 8-bit sRGB quantization).
        acc0 = acc1 = acc2 = 0.0
        s_gauss = rng.gauss
        to_u8 = _fast_linear_to_srgb_u8
        for p_idx in range(roi_patches):
            sw = patch_spec_weights[p_idx]
            for c in range(3):
                illum = illum_base[c] * (1.0 + f_skin * led_rgb[c] + s_skin * disp_rgb[c])
                diffuse = diffuse_rgb[c] * albedo_jitter * (1.0 + pulse_ac[c] * pulse_jitter * p_val)
                lin = exp_scale * illum * (diffuse + spec_base * sw)
                shot = math.sqrt((lin if lin > 1e-6 else 1e-6) * ae_boost) * 0.0022
                u8 = to_u8(lin + s_gauss(0.0, shot + read_noise))
                if u8 >= 254:
                    clipped_skin += 1
                if u8 <= 28:
                    underexp_skin += 1
                total_skin += 1
                if c == 0:
                    acc0 += u8
                elif c == 1:
                    acc1 += u8
                else:
                    acc2 += u8
        inv_rp = 1.0 / roi_patches
        skin_u8_means.append((acc0 * inv_rp, acc1 * inv_rp, acc2 * inv_rp))

        # 4 spatial background patches (non-skin matte wall, 0 pulse).
        # Each background patch represents the spatial mean of 4 wall pixels
        # (0.5x per-pixel shot/read noise sigma before 8-bit sRGB readout).
        for b_idx, b_albedo in enumerate(BG_PATCH_ALBEDOS):
            rs_shift = rs_upper if b_idx < 2 else rs_mid
            f_bg = (
                led_depth * led_bg_coupling * math.sin(two_pi * led_hz * t_now + led_phase + rs_shift)
                if led_hz > 0.0
                else 0.0
            )
            # Low-frequency display modulation has negligible rolling-shutter phase shift.
            s_bg = disp_depth * disp_bg_coupling * _display_wave(disp_waveform, disp_hz, t_now, disp_phase)
            d_local = (
                distractor_depth * math.sin(two_pi * distractor_hz * t_now + distractor_phase)
                if (distractor_patch is not None and b_idx == distractor_patch and distractor_hz > 0.0)
                else 0.0
            )
            aj = bg_albedo_jitters[b_idx]
            lin0 = exp_scale * illum_base[0] * (1.0 + f_bg * led_rgb[0] + s_bg * disp_rgb[0] + d_local) * b_albedo[0] * aj
            lin1 = exp_scale * illum_base[1] * (1.0 + f_bg * led_rgb[1] + s_bg * disp_rgb[1] + d_local) * b_albedo[1] * aj
            lin2 = exp_scale * illum_base[2] * (1.0 + f_bg * led_rgb[2] + s_bg * disp_rgb[2] + d_local) * b_albedo[2] * aj
            s0 = math.sqrt((lin0 if lin0 > 1e-6 else 1e-6) * ae_boost) * 0.0010 + read_noise * 0.5
            s1 = math.sqrt((lin1 if lin1 > 1e-6 else 1e-6) * ae_boost) * 0.0010 + read_noise * 0.5
            s2 = math.sqrt((lin2 if lin2 > 1e-6 else 1e-6) * ae_boost) * 0.0010 + read_noise * 0.5
            u0 = to_u8(lin0 + s_gauss(0.0, s0))
            u1 = to_u8(lin1 + s_gauss(0.0, s1))
            u2 = to_u8(lin2 + s_gauss(0.0, s2))
            if u0 >= 254:
                bg_clipped[b_idx] += 1
            if u1 >= 254:
                bg_clipped[b_idx] += 1
            if u2 >= 254:
                bg_clipped[b_idx] += 1
            bg_total[b_idx] += 3
            bg_u8_patches[b_idx].append((float(u0), float(u1), float(u2)))

    grid_skin = sl._resample_to_30hz(times, skin_u8_means)
    grid_bgs = [sl._resample_to_30hz(times, series) for series in bg_u8_patches]

    # Compute raw-frame motion guards matching mirror.py and browser/site/app.js.
    diffs = sorted(
        abs(skin_u8_means[i + 1][k] - skin_u8_means[i][k])
        for i in range(len(skin_u8_means) - 1)
        for k in range(3)
    )
    p95_frame_diff = diffs[int(0.95 * (len(diffs) - 1))]
    browser_motion_hits = sum(
        1
        for i in range(len(skin_u8_means) - 1)
        if any(abs(skin_u8_means[i + 1][k] - skin_u8_means[i][k]) > 5.0 for k in range(3))
    )
    browser_motion_frac = browser_motion_hits / max(1, len(skin_u8_means))

    # Face-only telemetry matching Trial 3 sim_skin_light.py.
    ch_means = [sl._mean([c[k] for c in grid_skin]) for k in range(3)]
    luma_skin = [0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] for c in grid_skin]
    luma_ac_ratio = sl._std(luma_skin) / max(1e-6, sl._mean(luma_skin))
    norm_stds = [sl._std([c[k] for c in grid_skin]) / max(1.0, ch_means[k]) for k in range(3)]
    chroma_mod_index = max(abs(norm_stds[2] - norm_stds[0]), abs(norm_stds[2] - norm_stds[1]))

    bg_patch_stats = []
    for b_idx, series in enumerate(grid_bgs):
        b_means = [sl._mean([c[k] for c in series]) for k in range(3)]
        bg_patch_stats.append(
            {
                "min_channel_dn": round(min(b_means), 2),
                "max_channel_dn": round(max(b_means), 2),
                "clip_frac": round(bg_clipped[b_idx] / max(1, bg_total[b_idx]), 4),
            }
        )

    return {
        "skin_rgb": grid_skin,
        "bg_patches_rgb": grid_bgs,
        "face_telemetry": {
            "fps_actual": fps0,
            "fps_drift": fps_drift,
            "aliased_led_hz": round(sl.aliased_frequency_hz(led_hz, fps0), 4),
            "min_channel_dn": round(min(ch_means), 2),
            "green_mean_dn": round(ch_means[1], 2),
            "clip_frac": round(clipped_skin / max(1, total_skin), 4),
            "underexposed_frac": round(underexp_skin / max(1, total_skin), 4),
            "luma_ac_ratio": round(luma_ac_ratio, 5),
            "chroma_mod_index": round(chroma_mod_index, 5),
            "p95_frame_diff_dn": round(p95_frame_diff, 3),
            "browser_motion_frac": round(browser_motion_frac, 4),
        },
        "bg_patch_stats": bg_patch_stats,
    }


# ---------------------------------------------------------------------------
# Reference-Free Background Illumination Telemetry Extraction
# ---------------------------------------------------------------------------

def _linear_norm_channels(rgb_series: list[tuple[float, float, float]]) -> tuple[list[float], list[float], list[float]]:
    """Convert 8-bit sRGB series to linearized, DC-normalized, 1.6 s detrended RGB."""
    lin = [
        (
            sl.srgb_u8_to_linear(c[0]),
            sl.srgb_u8_to_linear(c[1]),
            sl.srgb_u8_to_linear(c[2]),
        )
        for c in rgb_series
    ]
    out = []
    for k in range(3):
        col = [v[k] for v in lin]
        m = max(1e-5, math.fsum(col) / len(col))
        norm = [v / m - 1.0 for v in col]
        out.append(detrend_sliding(norm, POS_WIN))
    return out[0], out[1], out[2]


def extract_background_telemetry(scene: dict) -> dict:
    """Compute reference-free background illumination telemetry from skin + background patches.

    Uses horizontal left/right patch pairs to preserve rolling-shutter row phase
    while rejecting localized single-side distractors (e.g., a monitor or moving
    object behind one shoulder).
    """
    skin_rgb = scene["skin_rgb"]
    bg_patches = scene["bg_patches_rgb"]
    bg_stats = scene["bg_patch_stats"]

    # Raw skin POS wave (exact Mirror algorithm).
    skin_pos_wave = sl.pos(skin_rgb)
    skin_powers, skin_peak_bpm, skin_qual, skin_amp = cardiac_spectrum_exact(skin_pos_wave)

    # Extract linearized normalized channels for valid background patches.
    valid_flags = [
        (
            st["min_channel_dn"] >= BG_VALID_MIN_DN
            and st["max_channel_dn"] <= BG_VALID_MAX_DN
            and st["clip_frac"] <= BG_VALID_MAX_CLIP
        )
        for st in bg_stats
    ]
    patch_ch = [_linear_norm_channels(bg) if ok else None for bg, ok in zip(bg_patches, valid_flags)]

    # Build spatially consistent row-pair consensus signals.
    # For each horizontal pair (left, right), if both patches are valid:
    # - Global illumination modulates both patches in phase with similar amplitude.
    # - A localized distractor hits only one patch -> low correlation & high RMS ratio.
    consensus_rows = []
    pair_diagnostics = []
    for row_idx, (i_left, i_right) in enumerate(BG_ROW_PAIRS):
        if patch_ch[i_left] is None or patch_ch[i_right] is None:
            pair_diagnostics.append({"row": row_idx, "valid": False, "reason": "patch_invalid"})
            continue
        l_r, l_g, l_b = patch_ch[i_left]
        r_r, r_g, r_b = patch_ch[i_right]
        l_y = [0.2126 * l_r[t] + 0.7152 * l_g[t] + 0.0722 * l_b[t] for t in range(SAMPLES)]
        r_y = [0.2126 * r_r[t] + 0.7152 * r_g[t] + 0.0722 * r_b[t] for t in range(SAMPLES)]
        rms_l = sl._std(l_y)
        rms_r = sl._std(r_y)
        corr_lr = _corr(l_y, r_y)
        rms_ratio = max(rms_l, rms_r) / max(1e-6, min(rms_l, rms_r))
        # Reject row if one side has above-noise broadband modulation absent on the other side.
        localized_distractor = (max(rms_l, rms_r) > BG_DISTRACTOR_RMS_MIN) and (
            corr_lr < BG_PAIR_AGREE_MIN or rms_ratio > 2.4
        )
        pair_diagnostics.append(
            {
                "row": row_idx,
                "valid": not localized_distractor,
                "corr_lr": round(corr_lr, 4),
                "rms_l": round(rms_l, 5),
                "rms_r": round(rms_r, 5),
                "localized_distractor": localized_distractor,
            }
        )
        if not localized_distractor:
            avg_r = [0.5 * (l_r[t] + r_r[t]) for t in range(SAMPLES)]
            avg_g = [0.5 * (l_g[t] + r_g[t]) for t in range(SAMPLES)]
            avg_b = [0.5 * (l_b[t] + r_b[t]) for t in range(SAMPLES)]
            avg_y = [0.5 * (l_y[t] + r_y[t]) for t in range(SAMPLES)]
            consensus_rows.append((row_idx, avg_r, avg_g, avg_b, avg_y))

    if not consensus_rows:
        return {
            "bg_usable": False,
            "bg_active": False,
            "bg_cardiac_rms": 0.0,
            "bg_peak_bpm": None,
            "bg_peak_snr": 0.0,
            "bg_peak_quality": 0.0,
            "bg_snr_at_skin_peak": 0.0,
            "coh_at_skin_peak": 0.0,
            "max_cardiac_coh": 0.0,
            "peak_diff_bpm": None,
            "skin_peak_bpm": skin_peak_bpm,
            "skin_quality": round(skin_qual, 4),
            "skin_amp": round(skin_amp, 6),
            "pair_diagnostics": pair_diagnostics,
            "consensus_rgb": None,
        }

    # Select the consensus row with highest cardiac-band SNR (avoids cancelling
    # two rows that have opposite rolling-shutter phases at 100/120 Hz!).
    best_row = None
    best_score = -1.0
    for row_tuple in consensus_rows:
        _, rr, rg, rb, ry = row_tuple
        # Include both luminance and blue-red chromaticity so purely chromatic
        # or achromatic variations are equally visible in the background spectrum.
        rb_diff = [rb[t] - rr[t] for t in range(SAMPLES)]
        p_y, pk_y, q_y = _cardiac_spectrum_fft(ry)
        p_c, _, _ = _cardiac_spectrum_fft(rb_diff)
        p_comb = [p_y[i] + 0.5 * p_c[i] for i in range(len(p_y))]
        med_p = max(1e-18, statistics.median(p_comb))
        max_p = max(p_comb)
        snr = max_p / med_p
        # Total cardiac-band RMS from Parseval ratio on the 42-180 BPM bins.
        # Scale by (df_fft / df_1800) = (1800 / 1024) for 1024-pt FFT grid.
        band_rms = math.sqrt(max(0.0, math.fsum(p_y) * (1024.0 / 1800.0) / (SAMPLES * SAMPLES * 0.375)))
        score = band_rms * math.sqrt(max(1.0, snr))
        if score > best_score:
            best_score = score
            best_row = (row_tuple, p_comb, pk_y, q_y, snr, band_rms)

    (row_idx, bg_r, bg_g, bg_b, bg_y), p_comb, _pk_y, bg_qual, bg_snr, bg_cardiac_rms = best_row
    bg_peak_idx = max(range(len(p_comb)), key=p_comb.__getitem__)
    bg_peak_bpm = BPM_MIN + bg_peak_idx
    med_bg = max(1e-18, statistics.median(p_comb))

    skin_idx = skin_peak_bpm - BPM_MIN
    # Peak background SNR within +/- 3 BPM of the skin POS peak.
    lo = max(0, skin_idx - 3)
    hi = min(len(p_comb), skin_idx + 4)
    bg_snr_at_skin_peak = max(p_comb[lo:hi]) / med_bg

    # Welch coherence between skin POS wave and consensus background (luminance
    # and chromaticity; cache segment FFTs to avoid redundant transforms).
    segs_skin_pos = _welch_segment_ffts(skin_pos_wave)
    segs_bg_y = _welch_segment_ffts(bg_y)
    bg_chroma = [bg_b[t] - bg_r[t] for t in range(SAMPLES)]
    segs_bg_c = _welch_segment_ffts(bg_chroma)
    msc_y, _, _ = _welch_coherence_from_ffts(segs_skin_pos, segs_bg_y)
    msc_c, _, _ = _welch_coherence_from_ffts(segs_skin_pos, segs_bg_c)
    msc = [max(msc_y[i], msc_c[i]) for i in range(len(msc_y))]
    coh_at_skin_peak = max(msc[lo:hi])
    max_cardiac_coh = max(msc)

    # Also measure coherence between skin normalized green and background luma
    # (critical when POS cancels achromatic LED flicker cleanly, or under chirp!).
    _, skin_g_norm, _ = _linear_norm_channels(skin_rgb)
    segs_skin_g = _welch_segment_ffts(skin_g_norm)
    msc_gy, _, _ = _welch_coherence_from_ffts(segs_skin_g, segs_bg_y)
    max_green_bg_coh = max(msc_gy)

    # Background is considered actively modulating in the cardiac band when
    # cardiac-band RMS exceeds the sensor noise floor AND either has a clear
    # narrowband peak OR broad cardiac-band energy coherent with skin green.
    bg_active = (bg_cardiac_rms >= BG_ACTIVE_RMS_MIN) and (
        bg_snr >= BG_PEAK_SNR_MIN or (bg_cardiac_rms >= 0.0055 and max_green_bg_coh >= 0.55)
    )

    return {
        "bg_usable": True,
        "selected_row": row_idx,
        "bg_active": bg_active,
        "bg_cardiac_rms": round(bg_cardiac_rms, 6),
        "bg_peak_bpm": bg_peak_bpm,
        "bg_peak_snr": round(bg_snr, 2),
        "bg_peak_quality": round(bg_qual, 4),
        "bg_snr_at_skin_peak": round(bg_snr_at_skin_peak, 2),
        "coh_at_skin_peak": round(coh_at_skin_peak, 4),
        "max_cardiac_coh": round(max_cardiac_coh, 4),
        "max_green_bg_coh": round(max_green_bg_coh, 4),
        "peak_diff_bpm": abs(skin_peak_bpm - bg_peak_bpm),
        "skin_peak_bpm": skin_peak_bpm,
        "skin_quality": round(skin_qual, 4),
        "skin_amp": round(skin_amp, 6),
        "pair_diagnostics": pair_diagnostics,
        "consensus_rgb": (bg_r, bg_g, bg_b, bg_y),
    }


# ---------------------------------------------------------------------------
# Evaluators: Existing Guards vs Reference-Free Background Telemetry Methods
# ---------------------------------------------------------------------------

def _pos_result_from_stats(
    method: str,
    bpm: int,
    qual: float,
    amp: float,
    extra_reasons: list[str] | None = None,
) -> dict:
    if extra_reasons:
        return {"method": method, "bpm": None, "reasons": sorted(set(extra_reasons)), "quality": 0.0}
    if amp < AMP_MIN or qual < QUALITY_MIN:
        return {"method": method, "bpm": None, "reasons": ["insufficient_signal"], "quality": round(qual, 4)}
    return {"method": method, "bpm": float(bpm), "reasons": [], "quality": round(qual, 4)}


def _pos_result(method: str, rgb: list[tuple[float, float, float]], extra_reasons: list[str] | None = None) -> dict:
    if extra_reasons:
        return {"method": method, "bpm": None, "reasons": sorted(set(extra_reasons)), "quality": 0.0}
    wave = sl.pos(rgb)
    bpm, qual, amp = sl.hann_spectrum_bpm(wave)
    return _pos_result_from_stats(method, bpm, qual, amp, None)


def _cancel_background_from_skin(
    skin_rgb: list[tuple[float, float, float]],
    consensus_rgb: tuple[list[float], list[float], list[float], list[float]],
    use_quadrature: bool = True,
) -> tuple[list[float], float]:
    """Orthogonalize linearized skin RGB + POS trace against consensus background.

    When use_quadrature=True, builds a mirror-padded Hilbert in-phase +
    quadrature basis (including 2nd-order nonlinear bg_y^2 harmonic terms) so
    cancellation is invariant to rolling-shutter row phase lag, tracks VFR
    chirps frame-by-frame, and suppresses 2*f_bg sRGB/POS harmonic leakage.
    """
    bg_r, bg_g, bg_b, bg_y = consensus_rgb
    bg_chroma_rg = [bg_r[t] - bg_g[t] for t in range(SAMPLES)]
    bg_chroma_bg = [bg_b[t] - bg_g[t] for t in range(SAMPLES)]
    bg_y2 = [v * v for v in bg_y]
    basis = [bg_y, bg_chroma_rg, bg_chroma_bg, bg_y2]
    if use_quadrature:
        basis.extend(
            [
                hilbert_quadrature(bg_y),
                hilbert_quadrature(bg_chroma_rg),
                hilbert_quadrature(bg_chroma_bg),
                hilbert_quadrature(bg_y2),
            ]
        )

    lin_skin = [
        (
            sl.srgb_u8_to_linear(c[0]),
            sl.srgb_u8_to_linear(c[1]),
            sl.srgb_u8_to_linear(c[2]),
        )
        for c in skin_rgb
    ]
    cleaned_cols = []
    r2_list = []
    for k in range(3):
        col = [v[k] for v in lin_skin]
        dc = max(1e-5, math.fsum(col) / len(col))
        norm = [v / dc - 1.0 for v in col]
        resid_ac, r2 = ridge_project_out(norm, basis, lam=RIDGE_LAMBDA)
        r2_list.append(r2)
        cleaned_cols.append([max(1e-4, dc * (1.0 + resid_ac[t])) * 255.0 for t in range(SAMPLES)])

    cleaned_rgb = [(cleaned_cols[0][t], cleaned_cols[1][t], cleaned_cols[2][t]) for t in range(SAMPLES)]
    wave = sl.pos(cleaned_rgb)
    # Mop up any residual sliding-POS nonlinear leakage along the background basis.
    pos_basis = [bg_y, bg_y2] + ([hilbert_quadrature(bg_y), hilbert_quadrature(bg_y2)] if use_quadrature else [])
    wave_clean, _ = ridge_project_out(wave, pos_basis, lam=1e-5)
    return wave_clean, statistics.mean(r2_list)


def evaluate_scene(scene: dict, include_zerolag_ablation: bool = False) -> tuple[list[dict], dict]:
    """Run all baseline guards and reference-free background telemetry methods."""
    skin_rgb = scene["skin_rgb"]
    ftel = scene["face_telemetry"]
    btel = extract_background_telemetry(scene)

    mirror_motion_fail = ftel["p95_frame_diff_dn"] > 5.0
    browser_motion_fail = ftel["browser_motion_frac"] > 0.05
    browser_light_fail = ftel["green_mean_dn"] < 22.0 or ftel["green_mean_dn"] > 247.0

    # Reuse exact raw POS metrics already computed inside extract_background_telemetry.
    raw_bpm = btel["skin_peak_bpm"]
    raw_qual = btel["skin_quality"]
    raw_amp = btel["skin_amp"]

    results = []

    # 1. Existing mirror.py motion guard + POS.
    results.append(
        _pos_result_from_stats(
            "pos_motion_guard", raw_bpm, raw_qual, raw_amp, ["motion"] if mirror_motion_fail else None
        )
    )

    # 2. Existing browser/site/app.js motion + green-level guard + POS.
    b_reasons = []
    if browser_motion_fail:
        b_reasons.append("motion")
    if browser_light_fail:
        b_reasons.append("lighting_bounds")
    results.append(
        _pos_result_from_stats("pos_browser_guard", raw_bpm, raw_qual, raw_amp, b_reasons or None)
    )

    # 3. Trial 3 face-only illumination guard (broadband luma_ac_ratio / chroma_mod_index).
    f_reasons = []
    if mirror_motion_fail:
        f_reasons.append("motion")
    if ftel["min_channel_dn"] < 30.0 or ftel["underexposed_frac"] > 0.20:
        f_reasons.append("underexposed_roi")
    if ftel["clip_frac"] > 0.05:
        f_reasons.append("specular_clipping")
    if ftel["luma_ac_ratio"] > 0.015 or ftel["chroma_mod_index"] > 0.008:
        f_reasons.append("illumination_modulation")
    if f_reasons:
        results.append(
            {"method": "pos_face_only_guard", "bpm": None, "reasons": sorted(f_reasons), "quality": 0.0}
        )
    else:
        lin_rgb = [
            (
                sl.srgb_u8_to_linear(c[0]) * 255.0,
                sl.srgb_u8_to_linear(c[1]) * 255.0,
                sl.srgb_u8_to_linear(c[2]) * 255.0,
            )
            for c in skin_rgb
        ]
        results.append(_pos_result("pos_face_only_guard", lin_rgb, None))

    # 4. Reference-free background coherence gate (abstain-only, unmodified POS).
    # Only abstains when background has LOCAL spectral power at the skin POS peak
    # (fundamental or 2nd harmonic) or high local coherence with active background
    # energy at that exact frequency — preserving non-coincident true positives.
    g_reasons = []
    if mirror_motion_fail:
        g_reasons.append("motion")
    if btel["bg_active"]:
        strong_narrow_bg = btel["bg_peak_snr"] >= BG_PEAK_SNR_MIN and btel["bg_peak_bpm"] is not None
        near_bg_peak = strong_narrow_bg and btel["peak_diff_bpm"] <= COINCIDENT_TOL_BPM
        near_bg_harmonic = (
            strong_narrow_bg
            and btel["bg_peak_snr"] >= 20.0
            and abs(raw_bpm - 2 * btel["bg_peak_bpm"]) <= HARMONIC_TOL_BPM
        )
        coherent_local_peak = (
            btel["coh_at_skin_peak"] >= BG_COH_GATE_MIN
            and btel["bg_snr_at_skin_peak"] >= BG_LOCAL_SNR_MIN
        )
        if near_bg_peak or near_bg_harmonic or coherent_local_peak:
            g_reasons.append(
                "coincident_background_frequency"
                if (near_bg_peak or near_bg_harmonic)
                else "background_illumination_confound"
            )
    results.append(
        _pos_result_from_stats("pos_bg_gate", raw_bpm, raw_qual, raw_amp, g_reasons or None)
    )

    # 5. Reference-free background-subspace orthogonalized POS (phase-tolerant
    #    mirror-Hilbert + 2nd-order cancellation + coincident/harmonic safety gate).
    if mirror_motion_fail:
        results.append({"method": "pos_bg_cancel", "bpm": None, "reasons": ["motion"], "quality": 0.0})
    elif not btel["bg_active"] or btel["consensus_rgb"] is None:
        # Quiet or unusable background: bypass cancellation so we never inject
        # background sensor noise into clean windows.
        results.append(_pos_result_from_stats("pos_bg_cancel", raw_bpm, raw_qual, raw_amp, None))
    else:
        wave, r2_removed = _cancel_background_from_skin(
            skin_rgb, btel["consensus_rgb"], use_quadrature=True
        )
        bpm, qual, amp = sl.hann_spectrum_bpm(wave)
        strong_narrow_bg = btel["bg_peak_snr"] >= BG_PEAK_SNR_MIN and btel["bg_peak_bpm"] is not None
        raw_was_coincident = strong_narrow_bg and (
            btel["peak_diff_bpm"] <= COINCIDENT_TOL_BPM
            or abs(raw_bpm - 2 * btel["bg_peak_bpm"]) <= HARMONIC_TOL_BPM
        )
        residual_coincident = strong_narrow_bg and abs(bpm - btel["bg_peak_bpm"]) <= COINCIDENT_TOL_BPM
        # Guard against catastrophic 2x harmonic doubling when a coincident
        # fundamental (e.g. 72 BPM) is notched out, leaving the pulse's own
        # 2nd harmonic (144 BPM) or residual 2*f_bg artifact as the top peak.
        residual_harmonic = (
            strong_narrow_bg
            and raw_was_coincident
            and abs(bpm - 2 * btel["bg_peak_bpm"]) <= HARMONIC_TOL_BPM
        )
        # When cancellation stripped substantial variance from the skin trace,
        # require residual quality above the 96th-percentile white-noise floor
        # (0.24 vs 0.18) to prevent post-notch noise-spike false positives.
        q_min = POST_CANCEL_QUALITY_MIN if r2_removed >= 0.25 else QUALITY_MIN

        if residual_coincident or residual_harmonic:
            results.append(
                {
                    "method": "pos_bg_cancel",
                    "bpm": None,
                    "reasons": ["coincident_background_frequency"],
                    "quality": round(qual, 4),
                }
            )
        elif amp < AMP_MIN or qual < q_min:
            reason = "coincident_background_frequency" if raw_was_coincident else "insufficient_signal"
            results.append(
                {"method": "pos_bg_cancel", "bpm": None, "reasons": [reason], "quality": round(qual, 4)}
            )
        else:
            results.append(
                {"method": "pos_bg_cancel", "bpm": float(bpm), "reasons": [], "quality": round(qual, 4)}
            )

    if include_zerolag_ablation:
        if mirror_motion_fail:
            results.append(
                {"method": "pos_bg_cancel_zerolag", "bpm": None, "reasons": ["motion"], "quality": 0.0}
            )
        elif not btel["bg_active"] or btel["consensus_rgb"] is None:
            results.append(_pos_result_from_stats("pos_bg_cancel_zerolag", raw_bpm, raw_qual, raw_amp, None))
        else:
            wave_z, _ = _cancel_background_from_skin(
                skin_rgb, btel["consensus_rgb"], use_quadrature=False
            )
            bpm_z, qual_z, amp_z = sl.hann_spectrum_bpm(wave_z)
            results.append(_pos_result_from_stats("pos_bg_cancel_zerolag", bpm_z, qual_z, amp_z, None))

    # Strip heavy time-series arrays from returned summary telemetry.
    btel_summary = {k: v for k, v in btel.items() if k != "consensus_rgb"}
    return results, btel_summary


# ---------------------------------------------------------------------------
# Study Runners & Quantitative Audits
# ---------------------------------------------------------------------------

def _pick_noncoincident_hr(base_hr: float, rng: random.Random, forbidden_bpms: tuple[float, ...]) -> float:
    for _ in range(20):
        cand = round(max(52.0, min(110.0, base_hr + rng.uniform(-6.0, 8.0))), 1)
        if all(abs(cand - f) >= 10.0 for f in forbidden_bpms):
            return cand
    return round(base_hr, 1)


def build_study(
    people_per_tone: int = 5,
    windows_per_person: int = 2,
    seed: int = 202602,
) -> tuple[list[dict], list[dict]]:
    """Run paired multi-scenario synthetic study across skin tones and frame rates."""
    rng = random.Random(seed)
    bench_records = []
    audit_rows = []
    pid_num = 1

    # Known non-coincident confound frequencies to avoid accidental coincidence
    # in the non-coincident conditions (coincident conditions test coincidence explicitly).
    noncoincident_avoid = (69.0, 72.0, 81.0, 96.0, 120.0)

    for tone_key in TONES:
        for _ in range(people_per_tone):
            person_id = f"SYN{pid_num:02d}"
            pid_num += 1
            base_hr = rng.uniform(55.0, 62.0) if (pid_num % 2 == 0) else rng.uniform(86.0, 105.0)
            for w_idx in range(windows_per_person):
                base_true_bpm = _pick_noncoincident_hr(base_hr, rng, noncoincident_avoid)
                for sc_key, sc in SCENARIOS.items():
                    is_coinc = sc["coincident_bpm"] is not None
                    true_bpm = float(sc["coincident_bpm"]) if is_coinc else base_true_bpm
                    wid = (
                        f"{person_id}-d1-coinc-w{w_idx + 1}"
                        if is_coinc
                        else f"{person_id}-d1-w{w_idx + 1}"
                    )
                    start_s = float(100 + w_idx * 20) if is_coinc else float(w_idx * 20)
                    scene = simulate_scene_window(tone_key, sc_key, true_bpm, rng)
                    estimates, btel = evaluate_scene(scene)
                    if sc["pulse_enabled"]:
                        bench_records.append(
                            {
                                "schema": "mirrxor-bench/1",
                                "person_id": person_id,
                                "day": 1,
                                "start_s": start_s,
                                "duration_s": WINDOW_S,
                                "window_id": wid,
                                "role": "test",
                                "condition": sc_key,
                                "reference_bpm": true_bpm,
                                "subgroups": {"tone": tone_key},
                                "estimates": estimates,
                            }
                        )
                    audit_rows.append(
                        {
                            "tone": tone_key,
                            "scenario": sc_key,
                            "group": sc["group"],
                            "pulse_enabled": sc["pulse_enabled"],
                            "reference_bpm": true_bpm if sc["pulse_enabled"] else None,
                            "confound_bpm": sc["coincident_bpm"],
                            "face_telemetry": scene["face_telemetry"],
                            "bg_telemetry": btel,
                            "estimates": {e["method"]: e for e in estimates},
                        }
                    )
    return bench_records, audit_rows


def summarize_study(audit_rows: list[dict]) -> dict:
    """Compute per-scenario and per-group metrics including lost/gained true positives."""
    methods = (
        "pos_motion_guard",
        "pos_browser_guard",
        "pos_face_only_guard",
        "pos_bg_gate",
        "pos_bg_cancel",
    )

    def _agg_subset(rows: list[dict], pulse_enabled: bool) -> dict:
        n_total = len(rows)
        # Baseline true positives: windows where existing mirror.py motion guard + POS
        # accepts AND estimates within <= 5.0 BPM of true HR.
        base_tp_flags = []
        if pulse_enabled:
            for r in rows:
                b = r["estimates"]["pos_motion_guard"]
                base_tp_flags.append(b["bpm"] is not None and abs(b["bpm"] - r["reference_bpm"]) <= 5.0)
        n_base_tp = sum(base_tp_flags)

        out = {}
        for m in methods:
            errs = []
            over_10 = 0
            tp_count = 0
            lost_tp = 0
            gained_tp = 0
            decoy_fp = 0
            reasons = {}
            for idx, r in enumerate(rows):
                est = r["estimates"][m]
                if est["bpm"] is None:
                    for rsn in est["reasons"]:
                        reasons[rsn] = reasons.get(rsn, 0) + 1
                    if pulse_enabled and base_tp_flags[idx]:
                        lost_tp += 1
                else:
                    if not pulse_enabled:
                        decoy_fp += 1
                    else:
                        err = abs(est["bpm"] - r["reference_bpm"])
                        errs.append(err)
                        if err > 10.0:
                            over_10 += 1
                        is_tp = err <= 5.0
                        if is_tp:
                            tp_count += 1
                            if not base_tp_flags[idx]:
                                gained_tp += 1
                        elif base_tp_flags[idx]:
                            lost_tp += 1
            n_acc = len(errs) if pulse_enabled else decoy_fp
            entry = {
                "scheduled": n_total,
                "accepted": n_acc,
                "coverage": round(n_acc / n_total, 4) if n_total else None,
                "reasons": dict(sorted(reasons.items())),
            }
            if pulse_enabled:
                entry.update(
                    {
                        "mae_bpm": round(statistics.mean(errs), 3) if errs else None,
                        "over_10_count": over_10,
                        "confident_failure_rate": round(over_10 / n_acc, 4) if n_acc else 0.0,
                        "tp_le_5bpm_count": tp_count,
                        "baseline_tp_count": n_base_tp,
                        "lost_tp_count": lost_tp,
                        "lost_tp_rate": round(lost_tp / n_base_tp, 4) if n_base_tp else 0.0,
                        "gained_tp_count": gained_tp,
                        "net_tp_delta": gained_tp - lost_tp,
                    }
                )
            else:
                entry.update(
                    {
                        "decoy_false_positives": decoy_fp,
                        "decoy_fp_rate": round(decoy_fp / n_total, 4) if n_total else 0.0,
                    }
                )
            out[m] = entry
        return out

    by_scenario = {}
    for sc_key, sc in SCENARIOS.items():
        sub = [r for r in audit_rows if r["scenario"] == sc_key]
        by_tone = {}
        for tone_key in TONES:
            t_sub = [r for r in sub if r["tone"] == tone_key]
            by_tone[tone_key] = _agg_subset(t_sub, sc["pulse_enabled"])
        by_scenario[sc_key] = {
            "group": sc["group"],
            "description": sc["description"],
            "fps_actual": sc["fps_actual"],
            "aliased_led_hz": round(sl.aliased_frequency_hz(sc["led_hz"], sc["fps_actual"]), 4),
            "max_p95_frame_diff_dn": round(max(r["face_telemetry"]["p95_frame_diff_dn"] for r in sub), 3),
            "max_browser_motion_frac": round(max(r["face_telemetry"]["browser_motion_frac"] for r in sub), 4),
            "bg_active_rate": round(
                sum(1 for r in sub if r["bg_telemetry"]["bg_active"]) / max(1, len(sub)), 4
            ),
            "mean_bg_cardiac_rms": round(
                statistics.mean(r["bg_telemetry"]["bg_cardiac_rms"] for r in sub), 5
            ),
            "mean_coh_at_skin_peak": round(
                statistics.mean(r["bg_telemetry"]["coh_at_skin_peak"] for r in sub), 4
            ),
            "aggregate": _agg_subset(sub, sc["pulse_enabled"]),
            "by_tone": by_tone,
        }

    by_group = {}
    for grp in ("clean", "benign_noncardiac", "inband_noncoincident", "coincident", "zero_pulse_decoy", "physical_limit"):
        sub = [r for r in audit_rows if r["group"] == grp]
        by_group[grp] = _agg_subset(sub, pulse_enabled=(grp != "zero_pulse_decoy"))

    return {"by_group": by_group, "by_scenario": by_scenario}


def run_coincident_frequency_sweep(
    deltas_bpm: tuple[int, ...] = (0, 1, 2, 3, 4, 6, 8, 12, 24),
    trials_per_tone: int = 3,
    seed: int = 202603,
) -> dict:
    """Sweep |true_bpm - confound_bpm| across the 20 s Rayleigh resolution boundary."""
    rng = random.Random(seed)
    confound_bpm = 72.0
    out = {}
    for sc_key in ("coincident_led120_72bpm", "coincident_display_72bpm"):
        rows_by_delta = {}
        for delta in deltas_bpm:
            true_bpm = confound_bpm + float(delta)
            stats = {
                m: {"n": 0, "accepted": 0, "tp_le_5": 0, "over_10": 0, "abstained": 0}
                for m in ("pos_motion_guard", "pos_bg_gate", "pos_bg_cancel")
            }
            for tone_key in TONES:
                for _ in range(trials_per_tone):
                    scene = simulate_scene_window(tone_key, sc_key, true_bpm, rng)
                    estimates, _ = evaluate_scene(scene)
                    by_m = {e["method"]: e for e in estimates}
                    for m in stats:
                        s = stats[m]
                        s["n"] += 1
                        est = by_m[m]
                        if est["bpm"] is None:
                            s["abstained"] += 1
                        else:
                            s["accepted"] += 1
                            err = abs(est["bpm"] - true_bpm)
                            if err <= 5.0:
                                s["tp_le_5"] += 1
                            if err > 10.0:
                                s["over_10"] += 1
            rows_by_delta[str(delta)] = {
                m: {
                    "n": s["n"],
                    "coverage": round(s["accepted"] / s["n"], 4),
                    "tp_rate": round(s["tp_le_5"] / s["n"], 4),
                    "over_10_count": s["over_10"],
                    "abstained": s["abstained"],
                }
                for m, s in stats.items()
            }
        out[sc_key] = rows_by_delta
    return out


def run_rolling_shutter_ablation(
    phase_degs: tuple[int, ...] = (0, 30, 60, 90, 120, 180),
    trials_per_tone: int = 3,
    seed: int = 202604,
) -> dict:
    """Compare zero-lag vs quadrature background cancellation across rolling-shutter lags.

    Uses green-peaked phosphor 120 Hz LED at 29.6 fps (96 BPM hijack) so POS
    does not accidentally cancel the flicker by sign opposition, cleanly
    exposing the 90-degree phase-lag failure of zero-lag background regression.
    """
    rng = random.Random(seed)
    out = {}
    for deg in phase_degs:
        rad = math.radians(deg)
        stats = {
            m: {"n": 0, "tp_le_5": 0, "over_10": 0, "errs": []}
            for m in ("pos_motion_guard", "pos_bg_cancel_zerolag", "pos_bg_cancel")
        }
        for tone_key in TONES:
            for trial_idx in range(trials_per_tone):
                true_bpm = 64.0 + 4.0 * trial_idx  # Well separated from 96 BPM alias.
                scene = simulate_scene_window(
                    tone_key,
                    "led120_phosphor_96bpm",
                    true_bpm,
                    rng,
                    rolling_shutter_phase_rad=rad,
                )
                estimates, _ = evaluate_scene(scene, include_zerolag_ablation=True)
                by_m = {e["method"]: e for e in estimates}
                for m in stats:
                    est = by_m[m]
                    stats[m]["n"] += 1
                    if est["bpm"] is not None:
                        err = abs(est["bpm"] - true_bpm)
                        stats[m]["errs"].append(err)
                        if err <= 5.0:
                            stats[m]["tp_le_5"] += 1
                        if err > 10.0:
                            stats[m]["over_10"] += 1
        out[str(deg)] = {
            m: {
                "n": s["n"],
                "accepted": len(s["errs"]),
                "tp_rate": round(s["tp_le_5"] / s["n"], 4),
                "mae_bpm": round(statistics.mean(s["errs"]), 3) if s["errs"] else None,
                "over_10_count": s["over_10"],
            }
            for m, s in stats.items()
        }
    return out


def run_all() -> dict:
    """Execute full synthetic study, validate mirrxor-bench/1 contract, and return report."""
    bench_records, audit_rows = build_study()
    raws = [json.loads(json.dumps(r)) for r in bench_records]
    validated = bench_schema.validate_records(raws)
    bench_report = bench_score.score(
        validated,
        baseline="pos_motion_guard",
        baseline_condition="clean_diffuse_30fps",
        min_group_people=5,
        seed=42,
        resamples=300,
    )
    summary = summarize_study(audit_rows)
    coincident_sweep = run_coincident_frequency_sweep()
    rs_ablation = run_rolling_shutter_ablation()

    return {
        "prototype_study": {
            "note": "Synthetic skin + background patch optical simulation only; no cameras or human data.",
            "people_per_tone": 5,
            "total_people": 15,
            "windows_per_person": 2,
            "scenarios": list(SCENARIOS.keys()),
            "seed": 202602,
            "aliasing_matrix_hz_bpm": {
                "led_120hz_at_30_0fps": [0.0, 0.0],
                "led_120hz_at_29_0fps": [
                    round(sl.aliased_frequency_hz(120.0, 29.0), 4),
                    round(sl.aliased_frequency_hz(120.0, 29.0) * 60.0, 2),
                ],
                "led_120hz_at_29_6fps": [
                    round(sl.aliased_frequency_hz(120.0, 29.6), 4),
                    round(sl.aliased_frequency_hz(120.0, 29.6) * 60.0, 2),
                ],
                "led_120hz_at_29_7fps": [
                    round(sl.aliased_frequency_hz(120.0, 29.7), 4),
                    round(sl.aliased_frequency_hz(120.0, 29.7) * 60.0, 2),
                ],
                "led_100hz_at_24_5fps": [
                    round(sl.aliased_frequency_hz(100.0, 24.5), 4),
                    round(sl.aliased_frequency_hz(100.0, 24.5) * 60.0, 2),
                ],
                "pwm_240hz_at_29_85fps": [
                    round(sl.aliased_frequency_hz(240.0, 29.85), 4),
                    round(sl.aliased_frequency_hz(240.0, 29.85) * 60.0, 2),
                ],
            },
        },
        "bench_summary": {
            "schema": bench_report["schema"],
            "inputs": bench_report["inputs"],
            "held_out_baseline_subgroups": bench_report["splits"]["held_out_people"]["subgroups"],
            "held_out_conditions": {
                c: {
                    arm: {
                        k: v
                        for k, v in stats.items()
                        if k in ("scheduled", "n", "coverage", "mae", "over_10", "reasons")
                    }
                    for arm, stats in block["arms"].items()
                }
                for c, block in bench_report["splits"]["held_out_people"]["conditions"].items()
            },
        },
        "group_summary": summary["by_group"],
        "scenario_audit": summary["by_scenario"],
        "coincident_frequency_sweep": coincident_sweep,
        "rolling_shutter_ablation": rs_ablation,
    }


def main() -> None:
    report = run_all()
    out_path = Path(__file__).with_name("bg_telemetry_results.json")
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
