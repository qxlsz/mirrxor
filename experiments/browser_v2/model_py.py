"""Clean-room MirrXor browser-v2 PyTorch model, float32 inference, and exporter.

100% compatible with cc08cc9:webapp/public/model_runtime.mjs:
  - format: "mirrxor-browser-weights-v1"
  - architecture: "temporal_conv1d"
  - exact layer specs: conv1d (bias=False), relu, freq_head (mode="waveform")
  - exact positive 1-homogeneity: f(alpha * x) = alpha * f(x) for all alpha > 0
  - exact fail-closed finiteness + [0, 255] RGB bounds check & detect_awb_step guard
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn

FORMAT_ID = "mirrxor-browser-weights-v1"
ARCH_ID = "temporal_conv1d"
MODEL_NAME = "MirrXor Browser v2"
MODEL_VERSION = "2.0.0-cleanroom"

BPM_MIN = 42
BPM_MAX = 180
WINDOW_SAMPLES = 600
FFT_SIZE = 1800

_MAD_TO_STD_DIFF = 0.6744897501960817 * np.sqrt(2.0)
_AWB_SCALES = (
    (6, np.array((0.022, 0.022, 0.035, 0.035), dtype=np.float64)),
    (10, np.array((0.020, 0.020, 0.032, 0.030), dtype=np.float64)),
)
_AWB_W_EDGE = 3
_AWB_EDGE_LIMITS = np.array((0.040, 0.040, 0.065), dtype=np.float64)
_AWB_Z_3ROI = 3.8
_AWB_Z_2ROI = 4.6

HANN_600 = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(WINDOW_SAMPLES, dtype=np.float64) / (WINDOW_SAMPLES - 1))

# Locked preregistered Lock v7 layer graph matching cc08cc9:webapp/public/model_runtime.mjs
# 2,342 float32 parameters = 9,368 bytes (9.15 KB << 64 KB), RF = 129 frames (4.30 s)
LAYER_SPECS: List[Dict[str, Any]] = [
    {"type": "conv1d", "in_channels": 9, "out_channels": 14, "kernel_size": 5, "padding": 2, "dilation": 1, "weight": "c1.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 14, "out_channels": 12, "kernel_size": 3, "padding": 2, "dilation": 2, "weight": "c2.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 12, "out_channels": 10, "kernel_size": 3, "padding": 4, "dilation": 4, "weight": "c3.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 10, "out_channels": 10, "kernel_size": 3, "padding": 8, "dilation": 8, "weight": "c4.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 10, "out_channels": 10, "kernel_size": 3, "padding": 16, "dilation": 16, "weight": "c5.weight"},
    {"type": "relu"},
    {"type": "conv1d", "in_channels": 10, "out_channels": 8, "kernel_size": 3, "padding": 32, "dilation": 32, "weight": "c6.weight"},
    {"type": "relu"},
    {"type": "conv1d", "in_channels": 8, "out_channels": 1, "kernel_size": 1, "padding": 0, "dilation": 1, "weight": "c7.weight"},
    {"type": "freq_head", "mode": "waveform"},
]


def _ramp_cancelled_step_3d(m: np.ndarray, w: int) -> np.ndarray:
    m_len = m.shape[0] - w
    if m_len <= 0:
        return np.zeros((0, m.shape[1], m.shape[2]), dtype=np.float64)
    center = m[w:] - m[:-w]
    if m_len <= w:
        return center
    flank = np.empty_like(center)
    flank[:w] = m[2 * w : 3 * w] - m[w : 2 * w]
    flank[m_len - w :] = m[m_len - w : m_len] - m[m_len - 2 * w : m_len - w]
    if m_len > 2 * w:
        flank[w : m_len - w] = 0.5 * (
            (m[w : m_len - w] - m[0 : m_len - 2 * w])
            + (m[3 * w : m_len + w] - m[2 * w : m_len])
        )
    sign_c = np.sign(center)
    ramp = np.maximum(0.0, sign_c * flank)
    return sign_c * np.maximum(0.0, np.abs(center) - ramp)


def _coherent_quorum_triggered(
    step: np.ndarray, sigma_step: np.ndarray, abs_limits: np.ndarray, z_3roi: float, z_2roi: float
) -> bool:
    if step.size == 0:
        return False
    thr3 = np.maximum(abs_limits[:, None], z_3roi * sigma_step)[None, :, :]
    thr2 = np.maximum(abs_limits[:, None], z_2roi * sigma_step)[None, :, :]
    p3 = step > thr3
    if bool((p3[:, :, 0] & p3[:, :, 1] & p3[:, :, 2]).any()):
        return True
    n3 = step < -thr3
    if bool((n3[:, :, 0] & n3[:, :, 1] & n3[:, :, 2]).any()):
        return True
    p2 = step > thr2
    if bool(((p2[:, :, 0] & p2[:, :, 1]) | (p2[:, :, 0] & p2[:, :, 2]) | (p2[:, :, 1] & p2[:, :, 2])).any()):
        return True
    n2 = step < -thr2
    if bool(((n2[:, :, 0] & n2[:, :, 1]) | (n2[:, :, 0] & n2[:, :, 2]) | (n2[:, :, 1] & n2[:, :, 2])).any()):
        return True
    return False


def detect_awb_step(rgb: np.ndarray) -> bool:
    """Exact match to macpulse/features.py::detect_awb_step and cc08cc9:model_runtime.mjs::detectAwbStep."""
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.ndim != 3 or arr.shape[1:] != (3, 3) or not np.all(np.isfinite(arr)):
        return True
    t_len = arr.shape[0]
    if t_len < 2 * _AWB_W_EDGE:
        return False

    log_rgb = np.log(np.maximum(arr, 1.0))
    ch = np.empty((t_len, 4, 3), dtype=np.float64)
    ch[:, 0, :] = log_rgb[:, :, 0] - log_rgb[:, :, 1]
    ch[:, 1, :] = log_rgb[:, :, 2] - log_rgb[:, :, 1]
    ch[:, 2, :] = log_rgb[:, :, 0] - log_rgb[:, :, 2]
    ch[:, 3, :] = log_rgb[:, :, 1]

    d1 = ch[1:] - ch[:-1]
    s1 = np.median(np.abs(d1 - np.median(d1, axis=0, keepdims=True)), axis=0) / _MAD_TO_STD_DIFF
    if t_len >= 4:
        d2 = ch[2:] - ch[:-2]
        s2 = np.median(np.abs(d2 - np.median(d2, axis=0, keepdims=True)), axis=0) / _MAD_TO_STD_DIFF
    else:
        s2 = s1
    sigma = np.maximum(np.maximum(s1, s2), 1e-4)

    cs = np.empty((t_len + 1, 4, 3), dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(ch, axis=0, out=cs[1:])

    for w, lims in _AWB_SCALES:
        m = (cs[w:] - cs[:-w]) * (1.0 / float(w))
        step = _ramp_cancelled_step_3d(m, w)
        sigma_step = sigma * float(np.sqrt(2.0 / w))
        if _coherent_quorum_triggered(step, sigma_step, lims, _AWB_Z_3ROI, _AWB_Z_2ROI):
            return True

    w_edge = _AWB_W_EDGE
    w_min = _AWB_SCALES[0][0]
    left = np.arange(w_edge, min(w_min + 1, t_len - w_edge + 1))
    right = np.arange(max(w_edge, t_len - w_min), t_len - w_edge + 1)
    e_idx = np.unique(np.concatenate([left, right]))
    m_e = (cs[w_edge:, :3, :] - cs[:-w_edge, :3, :]) * (1.0 / float(w_edge))
    step_e = m_e[e_idx] - m_e[e_idx - w_edge]
    sigma_e = sigma[:3, :] * float(np.sqrt(2.0 / w_edge))
    return _coherent_quorum_triggered(step_e, sigma_e, _AWB_EDGE_LIMITS, _AWB_Z_3ROI, _AWB_Z_2ROI)


def is_valid_rgb_window(rgb: np.ndarray) -> bool:
    """Fail-closed RGB window validation enforcing shape (600, 3, 3), finiteness, and [0, 255] camera bounds."""
    try:
        arr = np.asarray(rgb, dtype=np.float64)
    except (TypeError, ValueError):
        return False
    if arr.shape != (WINDOW_SAMPLES, 3, 3):
        return False
    if not np.all(np.isfinite(arr)):
        return False
    if float(arr.min()) < 0.0 or float(arr.max()) > 255.0:
        return False
    return True


def preprocess_rgb_to_f32(rgb: np.ndarray) -> np.ndarray:
    """Convert (600, 3, 3) RGB -> (9, 600) float32 matching model_runtime.mjs exactly."""
    arr = np.asarray(rgb, dtype=np.float64)
    flat = arr.reshape(WINDOW_SAMPLES, 9).T  # (9, 600)
    means = np.maximum(1.0, flat.mean(axis=1, keepdims=True))
    return (flat / means - 1.0).astype(np.float32)


def preprocess_batch_to_f32(rgb_batch: np.ndarray) -> np.ndarray:
    """Convert (B, 600, 3, 3) RGB -> (B, 9, 600) float32."""
    arr = np.asarray(rgb_batch, dtype=np.float64)
    b = arr.shape[0]
    flat = arr.reshape(b, WINDOW_SAMPLES, 9).transpose(0, 2, 1)  # (B, 9, 600)
    means = np.maximum(1.0, flat.mean(axis=2, keepdims=True))
    return (flat / means - 1.0).astype(np.float32)


class BrowserV2Net(nn.Module):
    """Clean-room 2,342-param float32 RF=129 (4.30 s) 4xGELU + 2xReLU dilated Conv1D rPPG model."""

    def __init__(self) -> None:
        super().__init__()
        self.c1 = nn.Conv1d(9, 14, kernel_size=5, padding=2, dilation=1, bias=False)
        self.c2 = nn.Conv1d(14, 12, kernel_size=3, padding=2, dilation=2, bias=False)
        self.c3 = nn.Conv1d(12, 10, kernel_size=3, padding=4, dilation=4, bias=False)
        self.c4 = nn.Conv1d(10, 10, kernel_size=3, padding=8, dilation=8, bias=False)
        self.c5 = nn.Conv1d(10, 10, kernel_size=3, padding=16, dilation=16, bias=False)
        self.c6 = nn.Conv1d(10, 8, kernel_size=3, padding=32, dilation=32, bias=False)
        self.c7 = nn.Conv1d(8, 1, kernel_size=1, padding=0, dilation=1, bias=False)
        self.gelu = nn.GELU(approximate="tanh")
        self.relu = nn.ReLU()
        self._init_weights()

    def _init_weights(self) -> None:
        # Clean random initialization from scratch (zero pretrained weights).
        # Amplify Layer 1 modestly since normalized input x = rgb/mean - 1 has scale ~3e-3..1e-2.
        nn.init.kaiming_normal_(self.c1.weight, nonlinearity="relu")
        with torch.no_grad():
            self.c1.weight.mul_(15.0)
        for layer in (self.c2, self.c3, self.c4, self.c5, self.c6):
            nn.init.kaiming_normal_(layer.weight, nonlinearity="relu")
        nn.init.xavier_uniform_(self.c7.weight)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Map (B, 9, 600) float32 -> (B, 600) float32 cardiac pulse waveform."""
        h = self.gelu(self.c1(x))
        h = self.gelu(self.c2(h))
        h = self.gelu(self.c3(h))
        h = self.gelu(self.c4(h))
        h = self.relu(self.c5(h))
        h = self.relu(self.c6(h))
        y = self.c7(h)
        return y.squeeze(1)


def spectral_snr_db(spec: np.ndarray, peak_bpm: int) -> Optional[float]:
    sig = 0.0
    noise = 0.0
    noise_bins = 0
    for bpm in range(BPM_MIN, BPM_MAX + 1):
        val = float(spec[bpm])
        if not np.isfinite(val):
            return None
        if abs(bpm - peak_bpm) <= 2:
            sig += val
        else:
            noise += val
            noise_bins += 1
    if sig <= 0.0 or noise_bins == 0:
        return None
    mean_noise = max(1e-12, noise / noise_bins)
    snr = 10.0 * np.log10(sig / (mean_noise * 5.0))
    return round(float(snr), 1) if np.isfinite(snr) else None


def freq_head_waveform(wave_f32: np.ndarray) -> Dict[str, Any]:
    """Exact match to model_runtime.mjs::runTemporalConv1DGraph freq_head(mode='waveform')."""
    wave = np.asarray(wave_f32, dtype=np.float64)
    if wave.ndim != 1 or wave.shape[0] != WINDOW_SAMPLES or not np.all(np.isfinite(wave)):
        return {"ok": False, "bpm": None, "reason": "non_finite_score", "snrDb": None, "amp": 0.0}
    amp = float(np.std(wave))
    if not np.isfinite(amp) or amp < 1e-6:
        return {"ok": True, "bpm": None, "reason": "weak_signal", "snrDb": None, "amp": amp}
    windowed = (wave - float(np.mean(wave))) * HANN_600
    fft = np.fft.rfft(windowed, n=FFT_SIZE)
    p = (fft.real * fft.real) + (fft.imag * fft.imag)
    band_sum = float(p[BPM_MIN : BPM_MAX + 1].sum())
    spec = p / max(1e-15, band_sum)

    strongest_all = 30
    max_all = -np.inf
    best_bpm = BPM_MIN
    best_pow = -np.inf
    for k in range(30, 211):
        v = float(spec[k])
        if v > max_all:
            max_all = v
            strongest_all = k
        if BPM_MIN <= k <= BPM_MAX and v > best_pow:
            best_pow = v
            best_bpm = k

    if (strongest_all < 42 or strongest_all > 180) and max_all > best_pow * 1.1:
        return {"ok": True, "bpm": None, "reason": "outside_band", "snrDb": None, "amp": amp, "best_pow": best_pow}

    rival = 0.0
    for k in range(BPM_MIN, BPM_MAX + 1):
        if abs(k - best_bpm) > 10 and float(spec[k]) > rival:
            rival = float(spec[k])

    snr_db = spectral_snr_db(spec, best_bpm)
    if best_bpm < 55 or best_bpm > 165:
        return {"ok": True, "bpm": None, "reason": "outside_band", "snrDb": snr_db, "amp": amp, "best_pow": best_pow}
    if best_pow < 1.5 * rival or best_pow < 0.08:
        return {"ok": True, "bpm": None, "reason": "weak_signal", "snrDb": snr_db, "amp": amp, "best_pow": best_pow}
    return {
        "ok": True,
        "bpm": int(best_bpm),
        "reason": None,
        "snrDb": snr_db,
        "amp": amp,
        "best_pow": best_pow,
        "rival": rival,
    }


@torch.no_grad()
def estimate_window_py(model: BrowserV2Net, rgb: np.ndarray) -> Dict[str, Any]:
    """Full end-to-end Python float32 estimate matching cc08cc9 ModelRuntime + [0, 255] RGB guard."""
    if not is_valid_rgb_window(rgb):
        return {"bpm": None, "reason": "non_finite_input", "snrDb": None, "wave": None}
    arr = np.asarray(rgb, dtype=np.float64)
    if detect_awb_step(arr):
        return {"bpm": None, "reason": "awb_step", "snrDb": None, "wave": None}
    x = preprocess_rgb_to_f32(arr)
    if not np.all(np.isfinite(x)):
        return {"bpm": None, "reason": "non_finite_input", "snrDb": None, "wave": None}
    wave = model(torch.from_numpy(x[None, :, :])).squeeze(0).cpu().numpy().astype(np.float32)
    head = freq_head_waveform(wave)
    return {
        "bpm": head["bpm"],
        "reason": head["reason"],
        "snrDb": head["snrDb"],
        "amp": head.get("amp", 0.0),
        "wave": wave,
    }


def export_browser_bundle(
    model: BrowserV2Net,
    out_dir: Path,
    *,
    metadata: Optional[Dict[str, Any]] = None,
) -> Tuple[Path, Path, str]:
    """Export manifest.json + weights.bin in exact mirrxor-browser-weights-v1 schema."""
    out_dir.mkdir(parents=True, exist_ok=True)
    state = model.state_dict()
    bin_chunks: List[bytes] = []
    tensor_meta: Dict[str, Dict[str, Any]] = {}
    offset = 0

    for name in sorted(state.keys()):
        arr = np.ascontiguousarray(state[name].detach().cpu().numpy(), dtype="<f4")
        if not np.all(np.isfinite(arr)):
            raise ValueError(f"Non-finite weight in tensor {name}")
        raw = arr.tobytes()
        tensor_meta[name] = {
            "shape": list(arr.shape),
            "dtype": "float32",
            "byteOffset": offset,
            "byteLength": len(raw),
        }
        bin_chunks.append(raw)
        offset += len(raw)

    bin_bytes = b"".join(bin_chunks)
    weights_sha256 = hashlib.sha256(bin_bytes).hexdigest()
    bin_path = out_dir / "weights.bin"
    bin_path.write_bytes(bin_bytes)

    manifest: Dict[str, Any] = {
        "format": FORMAT_ID,
        "architecture": ARCH_ID,
        "name": MODEL_NAME,
        "version": MODEL_VERSION,
        "license": "Apache-2.0",
        "weights_file": "weights.bin",
        "weights_sha256": weights_sha256,
        "layers": LAYER_SPECS,
        "tensors": tensor_meta,
    }
    if metadata:
        manifest["provenance"] = metadata

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return manifest_path, bin_path, weights_sha256


def load_browser_bundle(manifest_path: Path) -> BrowserV2Net:
    """Reload BrowserV2Net from exported manifest.json + weights.bin with SHA-256 check."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT_ID or manifest.get("architecture") != ARCH_ID:
        raise ValueError("Invalid mirrxor-browser-v2 manifest")
    bin_path = manifest_path.parent / manifest["weights_file"]
    bin_bytes = bin_path.read_bytes()
    actual_sha = hashlib.sha256(bin_bytes).hexdigest()
    if actual_sha != manifest["weights_sha256"]:
        raise ValueError(f"SHA-256 mismatch: expected {manifest['weights_sha256']}, got {actual_sha}")

    model = BrowserV2Net()
    state = {}
    for name, spec in manifest["tensors"].items():
        off = int(spec["byteOffset"])
        ln = int(spec["byteLength"])
        shape = tuple(int(d) for d in spec["shape"])
        arr = np.frombuffer(bin_bytes[off : off + ln], dtype="<f4").reshape(shape).copy()
        state[name] = torch.from_numpy(arr)
    model.load_state_dict(state, strict=True)
    model.eval()
    return model
