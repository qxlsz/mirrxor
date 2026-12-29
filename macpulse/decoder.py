"""Streaming Pulse v0.4. Use only with informed consent."""
import mlx.core as mx
import numpy as np

from . import features as signal
from .stream import StreamingDecoder, REGIONS, WINDOW, blockiness
from .weights import load_weights


DTYPE = mx.float32
PERIODIC_CACHE_CLEAR = False


def _is_float32_dtype(dtype):
    if dtype == "float32" or dtype is np.float32:
        return True
    try:
        return bool(dtype == mx.float32)
    except TypeError:
        return False


def _is_device(value, target):
    if value is None or isinstance(value, str):
        return False
    try:
        return bool(value == target)
    except TypeError:
        return False


def _clear_metal_cache():
    fn = getattr(mx, "clear_cache", None) or getattr(mx.metal, "clear_cache", None)
    if fn is not None and mx.metal.is_available():
        fn()


class PulseDecoder(StreamingDecoder):
    def __init__(self, model_path, *, weight_loader=load_weights, include_signal=False,
                 device="auto", dtype=DTYPE):
        self.periodic_cache_clear = PERIODIC_CACHE_CLEAR
        self.fallback_used = False
        self.fallback_reason = None
        if not _is_float32_dtype(dtype):
            raise ValueError(f"PulseDecoder requires float32 execution; unsupported dtype: {dtype!r}")
        self.dtype = mx.float32
        raw_weights = np.asarray(weight_loader(model_path))
        if raw_weights.dtype != np.float32 or raw_weights.shape != (35,):
            raise ValueError(
                f"PulseDecoder requires float32 (35,) ranker weights, got {raw_weights.dtype} {raw_weights.shape}"
            )
        weights = np.ascontiguousarray(raw_weights, dtype=np.float32)
        if not np.all(np.isfinite(weights)):
            raise ValueError("PulseDecoder ranker weights must be finite")
        self._weights_f32 = weights
        self._tilt_f32 = np.ascontiguousarray(np.clip(signal.BPM / 90., .4, 1.5), dtype=np.float32)
        self._init_device(device)
        super().__init__(include_signal=include_signal)

    def _bind_device(self, target_device):
        with mx.stream(target_device):
            w = mx.array(self._weights_f32, dtype=mx.float32)
            t = mx.array(self._tilt_f32, dtype=mx.float32)
            mx.eval(w, t)
        self.device = target_device
        self.backend = "metal_float32" if target_device == mx.gpu else "cpu_float32"
        self.weights = w
        self.tilt = t

    def _activate_cpu_fallback(self, reason):
        self._bind_device(mx.cpu)
        self.fallback_used = True
        self.fallback_reason = reason

    def _init_device(self, device):
        if device is None or device == "auto":
            if mx.metal.is_available():
                try:
                    self._bind_device(mx.gpu)
                except Exception as exc:
                    self._activate_cpu_fallback(f"metal_init_error:{type(exc).__name__}")
            else:
                self._activate_cpu_fallback("metal_unavailable")
        elif device in ("gpu", "metal") or _is_device(device, mx.gpu):
            if not mx.metal.is_available():
                raise RuntimeError("PulseDecoder Metal device requested but unavailable")
            self._bind_device(mx.gpu)
        elif device == "cpu" or _is_device(device, mx.cpu):
            self._bind_device(mx.cpu)
        else:
            raise ValueError(f"Unsupported PulseDecoder device: {device!r}")

    def reset(self):
        self._reset_state()
        if _is_device(getattr(self, "device", None), mx.gpu):
            _clear_metal_cache()

    def close(self):
        """Release streaming buffers and reclaim Metal cache at decoder teardown."""
        self.reset()

    def _rank_on_device(self, arr, device):
        with mx.stream(device):
            scores = (mx.array(arr, dtype=mx.float32) @ self.weights) * self.tilt
            mx.eval(scores)
        return np.array(scores, dtype=np.float32, copy=True)

    def rank(self, matrix):
        """Return synchronized F32 scores for 139 candidate rates (Metal with CPU fallback)."""
        if self.weights.dtype != mx.float32 or self.tilt.dtype != mx.float32:
            raise ValueError("PulseDecoder requires float32 weights and tilt")
        raw = np.asarray(matrix)
        if raw.ndim != 2 or raw.shape != (len(signal.BPM), 35):
            raise ValueError(f"Expected ranker input shape {(len(signal.BPM), 35)}, got {raw.shape}")
        if not np.all(np.isfinite(raw)):
            return np.full(len(signal.BPM), np.nan, dtype=np.float32)
        with np.errstate(over="ignore", invalid="ignore"):
            arr = np.ascontiguousarray(raw, dtype=np.float32)
        if not np.all(np.isfinite(arr)):
            return np.full(len(signal.BPM), np.nan, dtype=np.float32)
        if self.device == mx.gpu:
            try:
                scores = self._rank_on_device(arr, mx.gpu)
            except Exception as exc:
                self._activate_cpu_fallback(f"metal_rank_error:{type(exc).__name__}")
                scores = self._rank_on_device(arr, mx.cpu)
            else:
                if not np.all(np.isfinite(scores)):
                    self._activate_cpu_fallback("metal_non_finite_score")
                    scores = self._rank_on_device(arr, mx.cpu)
            return scores
        return self._rank_on_device(arr, mx.cpu)

    def estimate_from_data(self, data):
        """Score and gate pre-transformed feature tuples with strict fail-closed finite checks."""
        matrix = np.asarray(data[0])
        if not np.all(np.isfinite(matrix)):
            return (
                dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["non_finite_input"]),
                np.full(len(signal.BPM), np.nan, dtype=np.float32),
            )
        scores = self.rank(matrix)
        if not np.all(np.isfinite(scores)):
            return (
                dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["non_finite_score"]),
                scores,
            )
        values = signal.measurements(data, scores)
        peak = float(scores.max())
        margin = peak - float(scores[abs(signal.BPM - values[0]) > 10].max())
        if not (np.isfinite(peak) and np.isfinite(margin)
                and all(np.isfinite(v) for v in values)):
            return (
                dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["non_finite_score"]),
                scores,
            )
        return signal.decide((values, peak, margin), signal.GATES), scores

    def estimate(self, rgb):
        rgb_arr = np.asarray(rgb)
        if not np.all(np.isfinite(rgb_arr)):
            return (
                dict(bpm=None, pos_bpm=None, quality=0.0, reasons=["non_finite_input"]),
                np.full(len(signal.BPM), np.nan, dtype=np.float32),
            )
        data = signal.transform(signal.features(rgb_arr))
        return self.estimate_from_data(data)
