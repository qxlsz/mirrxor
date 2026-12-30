"""Float32-locked NAX-TF32-safe MLX temporal_conv1d inference and pure-Python fallback.

Matches MirrXor's ``mirrxor-browser-weights-v1`` / ``temporal_conv1d`` bundle schema
and ``webapp/public/model_runtime.mjs`` so Apple Silicon ``mac_app`` builds can opt
into browser-compatible temporal neural rPPG weights with exact float32 parity.

Key guarantees:
  - Strictly enforces float32 (never silent float16/bfloat16 downgrade).
  - NAX-TF32-safe dilated Conv1D execution on Apple Silicon Metal GPU via exact
    IEEE-754 float32 elementwise multiply-reduce (avoiding silent ~10-bit TF32
    truncation in raw ``mx.conv1d`` on Apple M5 Max Metal NAX kernels).
  - Explicit 0..255 RGB bounds check and (600, 3, 3) shape check.
  - Fail-closed rejection on NaN, +Inf, -Inf, all-zero, or float32 subnormal
    (0 < |v| < FLT_MIN) corruption in inputs OR weights.
  - Exact AWB step guard matching ``webapp/public/model_runtime.mjs``.
  - Metal GPU default with automatic fail-closed CPU fallback on Metal error
    or non-finite Metal output.
  - Zero-dependency pure-Python float32 fallback when ``mlx`` (or ``numpy``)
    is absent at runtime (including stock macOS Python 3.9.6).
"""
from __future__ import annotations

from array import array
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import struct
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    import numpy as np  # type: ignore

    NUMPY_AVAILABLE = True
except ImportError:
    np = None  # type: ignore
    NUMPY_AVAILABLE = False

try:
    import mlx.core as mx  # type: ignore

    MLX_AVAILABLE = True
    MLX_VERSION: Optional[str] = getattr(mx, "__version__", "unknown")
except ImportError:
    mx = None  # type: ignore
    MLX_AVAILABLE = False
    MLX_VERSION = None


FORMAT_ID = "mirrxor-browser-weights-v1"
ARCH_ID = "temporal_conv1d"
WINDOW_SAMPLES = 600
NUM_ROIS = 3
NUM_RGB_CHANNELS = 3
INPUT_CHANNELS = 9
FFT_SIZE = 1800
BPM_MIN = 42
BPM_MAX = 180
MAX_BUNDLE_BYTES = 16 * 1024 * 1024

# Smallest positive normal IEEE-754 binary32 number: 2^-126 ~= 1.1754943508222875e-38.
FLOAT32_MIN_NORMAL = math.ldexp(1.0, -126)
FLOAT32_MAX_FINITE = (2.0 - math.ldexp(1.0, -23)) * math.ldexp(1.0, 127)
SQRT_2_OVER_PI = math.sqrt(2.0 / math.pi)

# Exact AWB step detector constants matching webapp/public/model_runtime.mjs
_MAD_TO_STD_DIFF = 0.6744897501960817 * math.sqrt(2.0)
_AWB_SCALES: Tuple[Tuple[int, Tuple[float, float, float, float]], ...] = (
    (6, (0.022, 0.022, 0.035, 0.035)),
    (10, (0.020, 0.020, 0.032, 0.030)),
)
_AWB_W_EDGE = 3
_AWB_EDGE_LIMITS: Tuple[float, float, float] = (0.040, 0.040, 0.065)
_AWB_Z_3ROI = 3.8
_AWB_Z_2ROI = 4.6

# Canonical clean-room 7-layer temporal_conv1d reference graph (1,832 params)
LAYER_SPECS: Tuple[Dict[str, Any], ...] = (
    {"type": "conv1d", "in_channels": 9, "out_channels": 12, "kernel_size": 5, "padding": 2, "dilation": 1, "weight": "c1.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 12, "out_channels": 10, "kernel_size": 3, "padding": 2, "dilation": 2, "weight": "c2.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 10, "out_channels": 10, "kernel_size": 3, "padding": 4, "dilation": 4, "weight": "c3.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 10, "out_channels": 8, "kernel_size": 3, "padding": 8, "dilation": 8, "weight": "c4.weight"},
    {"type": "gelu"},
    {"type": "conv1d", "in_channels": 8, "out_channels": 8, "kernel_size": 3, "padding": 16, "dilation": 16, "weight": "c5.weight"},
    {"type": "relu"},
    {"type": "conv1d", "in_channels": 8, "out_channels": 8, "kernel_size": 3, "padding": 32, "dilation": 32, "weight": "c6.weight"},
    {"type": "relu"},
    {"type": "conv1d", "in_channels": 8, "out_channels": 1, "kernel_size": 1, "padding": 0, "dilation": 1, "weight": "c7.weight"},
    {"type": "freq_head", "mode": "waveform"},
)

EXPECTED_TENSOR_SHAPES: Dict[str, Tuple[int, int, int]] = {
    "c1.weight": (12, 9, 5),
    "c2.weight": (10, 12, 3),
    "c3.weight": (10, 10, 3),
    "c4.weight": (8, 10, 3),
    "c5.weight": (8, 8, 3),
    "c6.weight": (8, 8, 3),
    "c7.weight": (1, 8, 1),
}
EXPECTED_TOTAL_PARAMS = 1832
EXPECTED_WEIGHTS_BYTES = EXPECTED_TOTAL_PARAMS * 4  # 7,328 bytes (7.16 KiB)

_HANN_600_LIST: Tuple[float, ...] = tuple(
    0.5 - 0.5 * math.cos(2.0 * math.pi * i / (WINDOW_SAMPLES - 1))
    for i in range(WINDOW_SAMPLES)
)
_HANN_600_NP = np.array(_HANN_600_LIST, dtype=np.float64) if NUMPY_AVAILABLE else None
_FFT_FACTORS = (2, 2, 2, 3, 3, 5, 5)


def _f32_scalar(val: float) -> float:
    return struct.unpack("<f", struct.pack("<f", float(val)))[0]


def _is_subnormal_f32(val: float) -> bool:
    av = abs(val)
    return 0.0 < av < FLOAT32_MIN_NORMAL


def _metal_available() -> bool:
    if not MLX_AVAILABLE or mx is None:
        return False
    metal = getattr(mx, "metal", None)
    if metal is None or not hasattr(metal, "is_available"):
        return False
    try:
        return bool(metal.is_available())
    except Exception:
        return False


def _clear_metal_cache() -> None:
    if not MLX_AVAILABLE or mx is None:
        return
    fn = getattr(mx, "clear_cache", None)
    if fn is None:
        metal = getattr(mx, "metal", None)
        fn = getattr(metal, "clear_cache", None) if metal is not None else None
    if fn is not None and _metal_available():
        fn()


def get_runtime_metadata() -> Dict[str, Any]:
    """Report runtime availability without crashing when MLX or NumPy is absent."""
    metal_ok = _metal_available()
    default_backend = (
        "mlx_metal_float32"
        if (MLX_AVAILABLE and metal_ok)
        else ("mlx_cpu_float32" if MLX_AVAILABLE else "pure_python_float32")
    )
    return {
        "mlx_available": bool(MLX_AVAILABLE),
        "mlx_version": MLX_VERSION,
        "metal_available": bool(metal_ok),
        "numpy_available": bool(NUMPY_AVAILABLE),
        "default_backend": default_backend,
        "locked_dtype": "float32",
    }


def _assert_float32_dtype_spec(dtype: Any, context: str = "dtype") -> None:
    """Strictly allow only float32; reject float16/bfloat16/float64/int/etc."""
    if dtype is None:
        return
    if isinstance(dtype, str):
        norm = dtype.strip().lower()
        if norm in ("float32", "fp32", "f32", "<f4", "mlx.core.float32"):
            return
        raise ValueError(f"Float32 lock violated for {context}: unsupported dtype {dtype!r}")
    if NUMPY_AVAILABLE and np is not None:
        if dtype is np.float32 or dtype == np.dtype(np.float32):
            return
    if MLX_AVAILABLE and mx is not None:
        try:
            if bool(dtype == mx.float32):
                return
        except TypeError:
            pass
    raise ValueError(f"Float32 lock violated for {context}: unsupported dtype {dtype!r}")


@dataclass(frozen=True)
class WeightBundle:
    """Validated float32 temporal_conv1d weight bundle (O, I, K layout)."""

    name: str
    version: str
    layers: Tuple[Dict[str, Any], ...]
    tensors: Dict[str, Tuple[Tuple[int, ...], Tuple[float, ...]]]
    total_params: int
    weights_sha256: str
    manifest: Dict[str, Any]


def _validate_weight_values(name: str, values: Sequence[float], shape: Tuple[int, ...]) -> Tuple[float, ...]:
    expected = 1
    for dim in shape:
        if not isinstance(dim, int) or isinstance(dim, bool) or dim <= 0:
            raise ValueError(f"Invalid shape {shape!r} for tensor {name}")
        expected *= dim
    if len(values) != expected:
        raise ValueError(f"Tensor {name} length mismatch: expected {expected}, got {len(values)}")

    out: List[float] = []
    any_nonzero = False
    for idx, raw in enumerate(values):
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ValueError(f"Non-numeric weight in {name}[{idx}]")
        v = float(raw)
        if not math.isfinite(v):
            raise ValueError(f"Non-finite weight ({v!r}) in {name}[{idx}]")
        if abs(v) > FLOAT32_MAX_FINITE:
            raise ValueError(f"Float32 overflow weight ({v!r}) in {name}[{idx}]")
        if _is_subnormal_f32(v):
            raise ValueError(f"Subnormal float32 weight ({v!r}) in {name}[{idx}]")
        f32 = _f32_scalar(v)
        if not math.isfinite(f32):
            raise ValueError(f"Non-finite float32 weight in {name}[{idx}]")
        if _is_subnormal_f32(f32):
            raise ValueError(f"Subnormal float32 weight after cast in {name}[{idx}]")
        if f32 != 0.0:
            any_nonzero = True
        out.append(f32)

    if not any_nonzero:
        raise ValueError(f"All-zero weight tensor rejected fail-closed: {name}")
    return tuple(out)


def parse_weight_bundle(
    manifest: Mapping[str, Any],
    binary_bytes: Optional[bytes] = None,
    *,
    strict_architecture_shapes: bool = False,
) -> WeightBundle:
    """Validate and parse a mirrxor-browser-weights-v1 temporal_conv1d bundle."""
    if not isinstance(manifest, Mapping):
        raise ValueError("Manifest must be a JSON object")
    if manifest.get("format") != FORMAT_ID:
        raise ValueError(f"Unsupported bundle format: {manifest.get('format')!r}")
    if manifest.get("architecture") != ARCH_ID:
        raise ValueError(f"Unsupported architecture: {manifest.get('architecture')!r}")

    layers_raw = manifest.get("layers")
    if not isinstance(layers_raw, list) or not layers_raw:
        raise ValueError("temporal_conv1d requires a non-empty layers list")
    tensors_spec = manifest.get("tensors")
    if not isinstance(tensors_spec, Mapping) or not tensors_spec:
        raise ValueError("Manifest missing tensors map")

    if binary_bytes is not None:
        if not isinstance(binary_bytes, (bytes, bytearray, memoryview)):
            raise TypeError("binary_bytes must be bytes-like")
        raw_bytes = bytes(binary_bytes)
        if len(raw_bytes) > MAX_BUNDLE_BYTES:
            raise ValueError("Weights binary exceeds 16 MiB limit")
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        expected_sha = manifest.get("weights_sha256")
        if expected_sha is not None and actual_sha != str(expected_sha).lower():
            raise ValueError(
                f"Weights SHA-256 checksum mismatch: expected {expected_sha}, got {actual_sha}"
            )
    else:
        raw_bytes = None
        actual_sha = str(manifest.get("weights_sha256") or "")

    parsed_tensors: Dict[str, Tuple[Tuple[int, ...], Tuple[float, ...]]] = {}
    total_params = 0

    for name, spec in tensors_spec.items():
        if not isinstance(spec, Mapping):
            raise ValueError(f"Malformed tensor spec: {name}")
        dtype_spec = spec.get("dtype", "float32")
        _assert_float32_dtype_spec(dtype_spec, context=f"tensor {name}")

        shape_raw = spec.get("shape")
        if not isinstance(shape_raw, list) or not shape_raw:
            raise ValueError(f"Invalid tensor shape for {name}: {shape_raw!r}")
        shape = tuple(int(d) if isinstance(d, int) and not isinstance(d, bool) else -1 for d in shape_raw)
        if any(d <= 0 for d in shape):
            raise ValueError(f"Invalid tensor shape for {name}: {shape_raw!r}")

        if strict_architecture_shapes and name in EXPECTED_TENSOR_SHAPES:
            if shape != EXPECTED_TENSOR_SHAPES[name]:
                raise ValueError(
                    f"Shape mismatch for {name}: expected {EXPECTED_TENSOR_SHAPES[name]}, got {shape}"
                )

        count = 1
        for d in shape:
            count *= d

        if "data" in spec and isinstance(spec["data"], list):
            vals = _validate_weight_values(name, spec["data"], shape)
        elif "byteOffset" in spec and "byteLength" in spec:
            if raw_bytes is None:
                raise ValueError(f"Manifest tensor {name} requires weights.bin binary bytes")
            off = spec["byteOffset"]
            ln = spec["byteLength"]
            if (
                not isinstance(off, int)
                or isinstance(off, bool)
                or not isinstance(ln, int)
                or isinstance(ln, bool)
                or off < 0
                or off % 4 != 0
                or ln != count * 4
                or off + ln > len(raw_bytes)
            ):
                raise ValueError(f"Out-of-bounds or misaligned tensor slice: {name}")
            unpacked = struct.unpack_from(f"<{count}f", raw_bytes, off)
            vals = _validate_weight_values(name, unpacked, shape)
        else:
            raise ValueError(f"Tensor {name} missing data or byteOffset/byteLength")

        parsed_tensors[name] = (shape, vals)
        total_params += count

    if strict_architecture_shapes:
        missing = [k for k in EXPECTED_TENSOR_SHAPES if k not in parsed_tensors]
        if missing:
            raise ValueError(f"Missing required temporal_conv1d tensors: {missing}")

    # Validate layer references, shapes, strides/padding/dilation, and channel consistency
    cur_c = INPUT_CHANNELS
    has_freq_head = False
    for idx, layer in enumerate(layers_raw):
        if not isinstance(layer, Mapping):
            raise ValueError(f"Malformed layer at index {idx}")
        ltype = layer.get("type")
        if ltype == "conv1d":
            w_name = layer.get("weight")
            if w_name not in parsed_tensors:
                raise ValueError(f"Layer {idx} missing weight tensor {w_name!r}")
            w_shape, _ = parsed_tensors[w_name]
            in_c = int(layer.get("in_channels", cur_c))
            out_c = int(layer["out_channels"])
            k_sz = int(layer["kernel_size"])
            stride = int(layer.get("stride", 1))
            padding = int(layer.get("padding", 0))
            dilation = int(layer.get("dilation", 1))
            if stride <= 0 or padding < 0 or dilation <= 0:
                raise ValueError(
                    f"Layer {idx} invalid conv1d params: stride={stride}, padding={padding}, dilation={dilation}"
                )
            if w_shape != (out_c, in_c, k_sz):
                raise ValueError(
                    f"Layer {idx} weight {w_name} shape {w_shape} != ({out_c}, {in_c}, {k_sz})"
                )
            if in_c != cur_c:
                raise ValueError(f"Layer {idx} channel mismatch: expected in_channels={cur_c}, got {in_c}")
            if layer.get("bias") is not None:
                b_name = layer["bias"]
                if b_name not in parsed_tensors:
                    raise ValueError(f"Layer {idx} missing bias tensor {b_name!r}")
                b_shape, _ = parsed_tensors[b_name]
                if b_shape != (out_c,):
                    raise ValueError(f"Layer {idx} bias {b_name} shape {b_shape} != ({out_c},)")
            cur_c = out_c
        elif ltype in ("gelu", "relu", "silu", "tanh"):
            pass
        elif ltype == "freq_head":
            mode = layer.get("mode", "waveform")
            if mode != "waveform":
                raise ValueError(f"Unsupported freq_head mode at index {idx}: {mode!r}")
            has_freq_head = True
        else:
            raise ValueError(f"Unsupported layer type at index {idx}: {ltype!r}")
    if not has_freq_head:
        raise ValueError("temporal_conv1d graph missing freq_head layer")

    return WeightBundle(
        name=str(manifest.get("name") or "MirrXor TemporalConv1D"),
        version=str(manifest.get("version") or "1.0.0"),
        layers=tuple(dict(layer) for layer in layers_raw),
        tensors=parsed_tensors,
        total_params=total_params,
        weights_sha256=actual_sha,
        manifest=dict(manifest),
    )


def load_weight_bundle(
    manifest_path: Path | str,
    *,
    strict_architecture_shapes: bool = False,
) -> WeightBundle:
    """Load and validate manifest.json (+ sibling weights.bin) from disk."""
    mpath = Path(manifest_path)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    bin_bytes: Optional[bytes] = None
    if isinstance(manifest, Mapping) and manifest.get("weights_file"):
        wfile = str(manifest["weights_file"])
        wrel = Path(wfile)
        if wrel.is_absolute() or ".." in wrel.parts:
            raise ValueError(f"Invalid weights_file path in manifest: {wfile!r}")
        parent_resolved = mpath.resolve().parent
        bin_path = (mpath.parent / wrel).resolve()
        try:
            bin_path.relative_to(parent_resolved)
        except ValueError as exc:
            raise ValueError(f"weights_file escapes manifest directory: {wfile!r}") from exc
        bin_bytes = bin_path.read_bytes()
    return parse_weight_bundle(
        manifest,
        bin_bytes,
        strict_architecture_shapes=strict_architecture_shapes,
    )


def serialize_weight_bundle(
    tensors_oik: Mapping[str, Sequence[float]],
    *,
    name: str = "MirrXor Synthetic TemporalConv1D",
    version: str = "1.0.0-synthetic",
    layers: Optional[Sequence[Mapping[str, Any]]] = None,
    tensor_shapes: Optional[Mapping[str, Sequence[int]]] = None,
) -> Tuple[Dict[str, Any], bytes]:
    """Serialize float32 tensors into exact mirrxor-browser-weights-v1 manifest + weights.bin."""
    shape_map: Mapping[str, Sequence[int]] = tensor_shapes if tensor_shapes is not None else EXPECTED_TENSOR_SHAPES
    layer_list = [dict(layer) for layer in (layers if layers is not None else LAYER_SPECS)]
    chunks: List[bytes] = []
    tensors_meta: Dict[str, Any] = {}
    offset = 0
    for t_name, raw_shape in shape_map.items():
        if t_name not in tensors_oik:
            raise ValueError(f"Missing tensor {t_name}")
        shape = tuple(int(d) for d in raw_shape)
        vals = _validate_weight_values(t_name, tensors_oik[t_name], shape)
        blob = struct.pack(f"<{len(vals)}f", *vals)
        chunks.append(blob)
        tensors_meta[t_name] = {
            "shape": list(shape),
            "dtype": "float32",
            "byteOffset": offset,
            "byteLength": len(blob),
        }
        offset += len(blob)
    bin_bytes = b"".join(chunks)
    sha = hashlib.sha256(bin_bytes).hexdigest()
    manifest: Dict[str, Any] = {
        "format": FORMAT_ID,
        "architecture": ARCH_ID,
        "name": name,
        "version": version,
        "license": "Apache-2.0",
        "weights_file": "weights.bin",
        "weights_sha256": sha,
        "layers": layer_list,
        "tensors": tensors_meta,
    }
    return manifest, bin_bytes


def build_synthetic_weight_bundle(
    seed_tag: str = "mirrxor_mlx_conv1d_parity_synth_v1",
) -> Tuple[WeightBundle, Dict[str, Any], bytes]:
    """Build deterministic clean-room synthetic float32 weights matching the canonical layout.

    All 1,832 weights are non-zero normal float32 values exercising every dilated
    conv1d layer, GELU, and ReLU. A mild green-minus-red BVP pass-through on
    hidden channels 0 and 1 ensures realistic synthetic cardiac windows produce
    both accepted BPM readings and rejected negative/artifact windows during parity.
    """
    def _seeded_normal_list(tag: str, n: int, scale: float) -> List[float]:
        out: List[float] = []
        counter = 0
        while len(out) < n:
            digest = hashlib.sha256(f"{seed_tag}:{tag}:{counter}".encode("ascii")).digest()
            counter += 1
            for j in range(0, 32, 8):
                if len(out) >= n:
                    break
                u1_int = int.from_bytes(digest[j : j + 4], "little")
                u2_int = int.from_bytes(digest[j + 4 : j + 8], "little")
                u1 = max(1e-7, (u1_int + 0.5) / 4294967296.0)
                u2 = (u2_int + 0.5) / 4294967296.0
                z0 = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
                val = _f32_scalar(z0 * scale)
                if abs(val) < 1e-4:
                    val = _f32_scalar(1e-4 if (u1_int & 1) else -1e-4)
                out.append(val)
        return out

    tensors_flat: Dict[str, List[float]] = {}
    c1 = _seeded_normal_list("c1", 12 * 9 * 5, 0.35)
    for roi in range(3):
        for k in range(5):
            k_w = 0.2 if k != 2 else 0.4
            idx_r0 = (0 * 9 + (roi * 3 + 0)) * 5 + k
            idx_g0 = (0 * 9 + (roi * 3 + 1)) * 5 + k
            idx_b0 = (0 * 9 + (roi * 3 + 2)) * 5 + k
            c1[idx_r0] = _f32_scalar(c1[idx_r0] - 2.2 * k_w)
            c1[idx_g0] = _f32_scalar(c1[idx_g0] + 4.4 * k_w)
            c1[idx_b0] = _f32_scalar(c1[idx_b0] - 2.2 * k_w)

            idx_r1 = (1 * 9 + (roi * 3 + 0)) * 5 + k
            idx_g1 = (1 * 9 + (roi * 3 + 1)) * 5 + k
            idx_b1 = (1 * 9 + (roi * 3 + 2)) * 5 + k
            c1[idx_r1] = _f32_scalar(c1[idx_r1] + 2.2 * k_w)
            c1[idx_g1] = _f32_scalar(c1[idx_g1] - 4.4 * k_w)
            c1[idx_b1] = _f32_scalar(c1[idx_b1] + 2.2 * k_w)
    tensors_flat["c1.weight"] = c1

    for name, (oc, ic, ksz), scale in (
        ("c2.weight", (10, 12, 3), 0.14),
        ("c3.weight", (10, 10, 3), 0.14),
        ("c4.weight", (8, 10, 3), 0.14),
        ("c5.weight", (8, 8, 3), 0.14),
        ("c6.weight", (8, 8, 3), 0.14),
    ):
        w = _seeded_normal_list(name, oc * ic * ksz, scale)
        w[(0 * ic + 0) * ksz + 1] = _f32_scalar(w[(0 * ic + 0) * ksz + 1] + 0.95)
        w[(1 * ic + 1) * ksz + 1] = _f32_scalar(w[(1 * ic + 1) * ksz + 1] + 0.95)
        tensors_flat[name] = w

    c7 = _seeded_normal_list("c7", 8, 0.18)
    c7[0] = _f32_scalar(0.85)
    c7[1] = _f32_scalar(-0.85)
    tensors_flat["c7.weight"] = c7

    manifest, bin_bytes = serialize_weight_bundle(tensors_flat)
    bundle = parse_weight_bundle(manifest, bin_bytes, strict_architecture_shapes=True)
    return bundle, manifest, bin_bytes


# ---------- Strict Input Validation & Guardrails ----------


def _validate_rgb_numpy(rgb: Any) -> Tuple[bool, Optional[str], Optional[Any]]:
    assert np is not None
    if rgb is None:
        return False, "invalid_input_type", None
    if isinstance(rgb, (str, bytes, dict)):
        return False, "invalid_input_type", None
    try:
        arr = np.asarray(rgb)
    except Exception:
        return False, "invalid_input_type", None
    if arr.dtype == np.bool_ or arr.dtype.kind not in ("i", "u", "f"):
        return False, "invalid_input_type", None
    if arr.ndim != 3 or arr.shape != (WINDOW_SAMPLES, NUM_ROIS, NUM_RGB_CHANNELS):
        return False, "invalid_shape", None
    arr_f64 = arr.astype(np.float64, copy=False)
    if not bool(np.all(np.isfinite(arr_f64))):
        return False, "non_finite_input", None
    if bool(np.any((arr_f64 < 0.0) | (arr_f64 > 255.0))):
        return False, "out_of_bounds_input", None
    abs_arr = np.abs(arr_f64)
    if bool(np.any((abs_arr > 0.0) & (abs_arr < FLOAT32_MIN_NORMAL))):
        return False, "subnormal_input", None
    if float(abs_arr.max()) == 0.0:
        return False, "all_zero_input", None
    return True, None, np.ascontiguousarray(arr_f64, dtype=np.float64)


def _validate_rgb_python(rgb: Any) -> Tuple[bool, Optional[str], Optional[List[List[List[float]]]]]:
    if rgb is None or isinstance(rgb, (str, bytes, dict)):
        return False, "invalid_input_type", None
    if hasattr(rgb, "tolist") and not isinstance(rgb, (list, tuple)):
        if hasattr(rgb, "dtype") and str(getattr(rgb, "dtype")) == "bool":
            return False, "invalid_input_type", None
        rgb = rgb.tolist()
    if not isinstance(rgb, (list, tuple)) or len(rgb) != WINDOW_SAMPLES:
        return False, "invalid_shape", None
    out: List[List[List[float]]] = []
    any_nonzero = False
    for t in range(WINDOW_SAMPLES):
        frame = rgb[t]
        if not isinstance(frame, (list, tuple)) or len(frame) != NUM_ROIS:
            return False, "invalid_shape", None
        f_out: List[List[float]] = []
        for r in range(NUM_ROIS):
            roi = frame[r]
            if not isinstance(roi, (list, tuple)) or len(roi) != NUM_RGB_CHANNELS:
                return False, "invalid_shape", None
            r_out: List[float] = []
            for c in range(NUM_RGB_CHANNELS):
                raw = roi[c]
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    return False, "invalid_input_type", None
                v = float(raw)
                if not math.isfinite(v):
                    return False, "non_finite_input", None
                if v < 0.0 or v > 255.0:
                    return False, "out_of_bounds_input", None
                if _is_subnormal_f32(v):
                    return False, "subnormal_input", None
                if v != 0.0:
                    any_nonzero = True
                r_out.append(v)
            f_out.append(r_out)
        out.append(f_out)
    if not any_nonzero:
        return False, "all_zero_input", None
    return True, None, out


# ---------- Exact AWB Step Detector (NumPy + Pure-Python) ----------


def _median_list(vals: List[float]) -> float:
    s = sorted(vals)
    n = len(s)
    mid = n >> 1
    return s[mid] if (n & 1) else 0.5 * (s[mid - 1] + s[mid])


def _awb_quorum_py(
    step: List[float],
    m_len: int,
    num_ch: int,
    sigma_step: List[float],
    abs_limits: Sequence[float],
) -> bool:
    if m_len <= 0:
        return False
    for c in range(num_ch):
        lim = abs_limits[c]
        thr30 = max(lim, _AWB_Z_3ROI * sigma_step[c * 3])
        thr31 = max(lim, _AWB_Z_3ROI * sigma_step[c * 3 + 1])
        thr32 = max(lim, _AWB_Z_3ROI * sigma_step[c * 3 + 2])
        thr20 = max(lim, _AWB_Z_2ROI * sigma_step[c * 3])
        thr21 = max(lim, _AWB_Z_2ROI * sigma_step[c * 3 + 1])
        thr22 = max(lim, _AWB_Z_2ROI * sigma_step[c * 3 + 2])
        for i in range(m_len):
            off = (i * num_ch + c) * 3
            v0, v1, v2 = step[off], step[off + 1], step[off + 2]
            if v0 > thr30 and v1 > thr31 and v2 > thr32:
                return True
            if v0 < -thr30 and v1 < -thr31 and v2 < -thr32:
                return True
            if (1 if v0 > thr20 else 0) + (1 if v1 > thr21 else 0) + (1 if v2 > thr22 else 0) >= 2:
                return True
            if (1 if v0 < -thr20 else 0) + (1 if v1 < -thr21 else 0) + (1 if v2 < -thr22 else 0) >= 2:
                return True
    return False


def detect_awb_step_py(rgb: List[List[List[float]]]) -> bool:
    """Zero-dependency pure-Python exact port of model_runtime.mjs::detectAwbStep."""
    t_len = len(rgb)
    if t_len < 2 * _AWB_W_EDGE:
        return False
    ch = [0.0] * (t_len * 12)
    for t in range(t_len):
        base = t * 12
        frame = rgb[t]
        for r in range(3):
            lr = math.log(max(frame[r][0], 1.0))
            lg = math.log(max(frame[r][1], 1.0))
            lb = math.log(max(frame[r][2], 1.0))
            ch[base + r] = lr - lg
            ch[base + 3 + r] = lb - lg
            ch[base + 6 + r] = lr - lb
            ch[base + 9 + r] = lg

    sigma = [0.0] * 12
    for k in range(12):
        d1 = [ch[(t + 1) * 12 + k] - ch[t * 12 + k] for t in range(t_len - 1)]
        m1 = _median_list(d1)
        s1 = _median_list([abs(x - m1) for x in d1]) / _MAD_TO_STD_DIFF
        if t_len >= 4:
            d2 = [ch[(t + 2) * 12 + k] - ch[t * 12 + k] for t in range(t_len - 2)]
            m2 = _median_list(d2)
            s2 = _median_list([abs(x - m2) for x in d2]) / _MAD_TO_STD_DIFF
        else:
            s2 = s1
        sigma[k] = max(s1, s2, 1e-4)

    cs = [0.0] * ((t_len + 1) * 12)
    for t in range(t_len):
        prev = t * 12
        nxt = (t + 1) * 12
        for k in range(12):
            cs[nxt + k] = cs[prev + k] + ch[prev + k]

    for w, lims in _AWB_SCALES:
        box_len = t_len - w + 1
        m_len = box_len - w
        if m_len <= 0:
            continue
        inv_w = 1.0 / float(w)
        m = [0.0] * (box_len * 12)
        for i in range(box_len):
            a = i * 12
            b = (i + w) * 12
            for k in range(12):
                m[a + k] = (cs[b + k] - cs[a + k]) * inv_w
        step = [0.0] * (m_len * 12)
        can_cancel = m_len >= 2 * w
        for i in range(m_len):
            for k in range(12):
                center = m[(i + w) * 12 + k] - m[i * 12 + k]
                if not can_cancel:
                    step[i * 12 + k] = center
                else:
                    if i < w:
                        flank = m[(i + 2 * w) * 12 + k] - m[(i + w) * 12 + k]
                    elif i >= m_len - w:
                        flank = m[i * 12 + k] - m[(i - w) * 12 + k]
                    else:
                        flank = 0.5 * (
                            (m[i * 12 + k] - m[(i - w) * 12 + k])
                            + (m[(i + 2 * w) * 12 + k] - m[(i + w) * 12 + k])
                        )
                    sign_c = 1.0 if center > 0.0 else (-1.0 if center < 0.0 else 0.0)
                    ramp = max(0.0, sign_c * flank)
                    step[i * 12 + k] = sign_c * max(0.0, abs(center) - ramp)
        sf = math.sqrt(2.0 / float(w))
        sigma_step = [s * sf for s in sigma]
        if _awb_quorum_py(step, m_len, 4, sigma_step, lims):
            return True

    w_e = _AWB_W_EDGE
    w_min = _AWB_SCALES[0][0]
    e_idx_set = set(range(w_e, min(w_min + 1, t_len - w_e + 1)))
    e_idx_set.update(range(max(w_e, t_len - w_min), t_len - w_e + 1))
    e_idx = sorted(e_idx_set)
    inv_we = 1.0 / float(w_e)
    m_e_len = t_len - w_e + 1
    m_e = [0.0] * (m_e_len * 9)
    for i in range(m_e_len):
        a = i * 12
        b = (i + w_e) * 12
        o = i * 9
        for k in range(9):
            m_e[o + k] = (cs[b + k] - cs[a + k]) * inv_we
    step_e = [0.0] * (len(e_idx) * 9)
    for j, idx in enumerate(e_idx):
        a = idx * 9
        b = (idx - w_e) * 9
        o = j * 9
        for k in range(9):
            step_e[o + k] = m_e[a + k] - m_e[b + k]
    ef = math.sqrt(2.0 / float(w_e))
    sigma_e = [sigma[k] * ef for k in range(9)]
    return _awb_quorum_py(step_e, len(e_idx), 3, sigma_e, _AWB_EDGE_LIMITS)


def detect_awb_step_np(arr: Any) -> bool:
    """Fast vectorized NumPy exact match of model_runtime.mjs::detectAwbStep."""
    assert np is not None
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

    def _quorum(step_arr: Any, sigma_step: Any, lims: Sequence[float]) -> bool:
        if step_arr.size == 0:
            return False
        abs_lims = np.asarray(lims, dtype=np.float64)[:, None]
        thr3 = np.maximum(abs_lims, _AWB_Z_3ROI * sigma_step)[None, :, :]
        thr2 = np.maximum(abs_lims, _AWB_Z_2ROI * sigma_step)[None, :, :]
        p3 = step_arr > thr3
        if bool((p3[:, :, 0] & p3[:, :, 1] & p3[:, :, 2]).any()):
            return True
        n3 = step_arr < -thr3
        if bool((n3[:, :, 0] & n3[:, :, 1] & n3[:, :, 2]).any()):
            return True
        p2 = step_arr > thr2
        if bool(((p2[:, :, 0] & p2[:, :, 1]) | (p2[:, :, 0] & p2[:, :, 2]) | (p2[:, :, 1] & p2[:, :, 2])).any()):
            return True
        n2 = step_arr < -thr2
        if bool(((n2[:, :, 0] & n2[:, :, 1]) | (n2[:, :, 0] & n2[:, :, 2]) | (n2[:, :, 1] & n2[:, :, 2])).any()):
            return True
        return False

    for w, lims in _AWB_SCALES:
        m = (cs[w:] - cs[:-w]) * (1.0 / float(w))
        m_len = m.shape[0] - w
        if m_len <= 0:
            continue
        center = m[w:] - m[:-w]
        if m_len < 2 * w:
            step = center
        else:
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
            step = sign_c * np.maximum(0.0, np.abs(center) - ramp)
        sigma_step = sigma * math.sqrt(2.0 / float(w))
        if _quorum(step, sigma_step, lims):
            return True

    w_e = _AWB_W_EDGE
    w_min = _AWB_SCALES[0][0]
    left = np.arange(w_e, min(w_min + 1, t_len - w_e + 1))
    right = np.arange(max(w_e, t_len - w_min), t_len - w_e + 1)
    e_idx = np.unique(np.concatenate([left, right]))
    m_e = (cs[w_e:, :3, :] - cs[:-w_e, :3, :]) * (1.0 / float(w_e))
    step_e = m_e[e_idx] - m_e[e_idx - w_e]
    sigma_e = sigma[:3, :] * math.sqrt(2.0 / float(w_e))
    return _quorum(step_e, sigma_e, _AWB_EDGE_LIMITS)


# ---------- Exact Spectral Frequency Head (NumPy + Pure-Python) ----------


def _complex_fft_1800_py(in_re: Sequence[float]) -> Tuple[List[float], List[float]]:
    """Zero-dependency mixed-radix FFT for N=1800 (2^3 * 3^2 * 5^2)."""
    src_re = [0.0] * FFT_SIZE
    src_im = [0.0] * FFT_SIZE
    dst_re = [0.0] * FFT_SIZE
    dst_im = [0.0] * FFT_SIZE
    limit = min(len(in_re), FFT_SIZE)
    for i in range(limit):
        src_re[i] = float(in_re[i])

    stride = 1
    two_pi = -2.0 * math.pi
    for radix in _FFT_FACTORS:
        m = FFT_SIZE // (radix * stride)
        angle_step = two_pi / (radix * stride)
        if radix == 2:
            for j in range(stride):
                ang = angle_step * j
                c = math.cos(ang)
                s = math.sin(ang)
                for k in range(m):
                    base_out = j + k * stride * 2
                    idx0 = j + k * stride
                    idx1 = idx0 + m * stride
                    a_re = src_re[idx0]
                    a_im = src_im[idx0]
                    b_re = src_re[idx1] * c - src_im[idx1] * s
                    b_im = src_re[idx1] * s + src_im[idx1] * c
                    dst_re[base_out] = a_re + b_re
                    dst_im[base_out] = a_im + b_im
                    dst_re[base_out + stride] = a_re - b_re
                    dst_im[base_out + stride] = a_im - b_im
        else:
            sub_step = two_pi / radix
            sub_cos = [[math.cos(sub_step * p * r) for r in range(radix)] for p in range(radix)]
            sub_sin = [[math.sin(sub_step * p * r) for r in range(radix)] for p in range(radix)]
            for j in range(stride):
                tw_c = [math.cos(angle_step * j * r) for r in range(radix)]
                tw_s = [math.sin(angle_step * j * r) for r in range(radix)]
                for k in range(m):
                    base_out = j + k * stride * radix
                    t_re = [0.0] * radix
                    t_im = [0.0] * radix
                    for r in range(radix):
                        idx = j + (k + r * m) * stride
                        sr = src_re[idx]
                        si = src_im[idx]
                        t_re[r] = sr * tw_c[r] - si * tw_s[r]
                        t_im[r] = sr * tw_s[r] + si * tw_c[r]
                    for p in range(radix):
                        sc = sub_cos[p]
                        ss = sub_sin[p]
                        sum_re = t_re[0]
                        sum_im = t_im[0]
                        for r in range(1, radix):
                            sum_re += t_re[r] * sc[r] - t_im[r] * ss[r]
                            sum_im += t_re[r] * ss[r] + t_im[r] * sc[r]
                        dst_re[base_out + p * stride] = sum_re
                        dst_im[base_out + p * stride] = sum_im
        stride *= radix
        src_re, dst_re = dst_re, src_re
        src_im, dst_im = dst_im, src_im
    return src_re, src_im


def _spectral_snr_db(spec: Sequence[float], peak_bpm: int) -> Optional[float]:
    sig = 0.0
    noise = 0.0
    noise_bins = 0
    for bpm in range(BPM_MIN, BPM_MAX + 1):
        val = float(spec[bpm])
        if not math.isfinite(val):
            return None
        if abs(bpm - peak_bpm) <= 2:
            sig += val
        else:
            noise += val
            noise_bins += 1
    if sig <= 0.0 or noise_bins == 0:
        return None
    mean_noise = max(1e-12, noise / noise_bins)
    snr = 10.0 * math.log10(sig / (mean_noise * 5.0))
    return round(snr, 1) if math.isfinite(snr) else None


def freq_head_waveform(wave_f32: Sequence[float], *, use_numpy: bool = False) -> Dict[str, Any]:
    """Exact match to webapp/public/model_runtime.mjs freq_head(mode='waveform')."""
    if use_numpy and NUMPY_AVAILABLE and np is not None:
        wave = np.asarray(wave_f32, dtype=np.float64)
        if wave.ndim != 1 or wave.shape[0] != WINDOW_SAMPLES or not bool(np.all(np.isfinite(wave))):
            return {"ok": False, "bpm": None, "reason": "non_finite_score", "snr_db": None, "trace": []}
        amp = float(np.std(wave))
        if not math.isfinite(amp) or amp < 1e-6:
            return {"ok": True, "bpm": None, "reason": "weak_signal", "snr_db": None, "trace": []}
        windowed = (wave - float(np.mean(wave))) * _HANN_600_NP
        fft = np.fft.rfft(windowed, n=FFT_SIZE)
        p = fft.real * fft.real + fft.imag * fft.imag
        band_sum = float(p[BPM_MIN : BPM_MAX + 1].sum())
        spec = p / max(1e-15, band_sum)
        spec_seq = spec.tolist()
        wave_list = wave.tolist()
    else:
        if len(wave_f32) != WINDOW_SAMPLES:
            return {"ok": False, "bpm": None, "reason": "non_finite_score", "snr_db": None, "trace": []}
        wave_list = [float(v) for v in wave_f32]
        if not all(math.isfinite(v) for v in wave_list):
            return {"ok": False, "bpm": None, "reason": "non_finite_score", "snr_db": None, "trace": []}
        mean_w = sum(wave_list) / WINDOW_SAMPLES
        amp = math.sqrt(sum((v - mean_w) * (v - mean_w) for v in wave_list) / WINDOW_SAMPLES)
        if not math.isfinite(amp) or amp < 1e-6:
            return {"ok": True, "bpm": None, "reason": "weak_signal", "snr_db": None, "trace": []}
        windowed_list = [(wave_list[i] - mean_w) * _HANN_600_LIST[i] for i in range(WINDOW_SAMPLES)]
        re, im = _complex_fft_1800_py(windowed_list)
        p_list = [re[k] * re[k] + im[k] * im[k] for k in range(901)]
        band_sum = sum(p_list[BPM_MIN : BPM_MAX + 1])
        denom = max(1e-15, band_sum)
        spec_seq = [v / denom for v in p_list]

    strongest_all = 30
    max_all = -math.inf
    best_bpm = BPM_MIN
    best_pow = -math.inf
    for k in range(30, 211):
        v = float(spec_seq[k])
        if v > max_all:
            max_all = v
            strongest_all = k
        if BPM_MIN <= k <= BPM_MAX and v > best_pow:
            best_pow = v
            best_bpm = k

    if (strongest_all < 42 or strongest_all > 180) and max_all > best_pow * 1.1:
        return {"ok": True, "bpm": None, "reason": "outside_band", "snr_db": None, "trace": []}

    rival = 0.0
    for k in range(BPM_MIN, BPM_MAX + 1):
        if abs(k - best_bpm) > 10 and float(spec_seq[k]) > rival:
            rival = float(spec_seq[k])

    snr_db = _spectral_snr_db(spec_seq, best_bpm)
    norm_trace = [max(-1.0, min(1.0, v / (3.0 * amp))) for v in wave_list]
    if best_bpm < 55 or best_bpm > 165:
        return {"ok": True, "bpm": None, "reason": "outside_band", "snr_db": snr_db, "trace": norm_trace}
    if best_pow < 1.5 * rival or best_pow < 0.08:
        return {"ok": True, "bpm": None, "reason": "weak_signal", "snr_db": snr_db, "trace": norm_trace}
    return {"ok": True, "bpm": int(best_bpm), "reason": None, "snr_db": snr_db, "trace": norm_trace}


# ---------- Pure-Python Float32 Runner (Zero Third-Party Dependencies) ----------


class PurePythonConv1DRunner:
    """Zero-dependency pure-Python float32 temporal_conv1d reference & fallback runner."""

    def __init__(self, bundle: WeightBundle, *, dtype: Any = "float32") -> None:
        _assert_float32_dtype_spec(dtype, context="PurePythonConv1DRunner.dtype")
        if not isinstance(bundle, WeightBundle):
            raise TypeError("bundle must be a validated WeightBundle")
        self.bundle = bundle
        self.dtype = "float32"
        self.backend = "pure_python_float32"
        self.mlx_available = bool(MLX_AVAILABLE)
        self.fallback_used = not bool(MLX_AVAILABLE)
        self.fallback_reason = None if MLX_AVAILABLE else "mlx_unavailable"
        self.total_params = bundle.total_params
        self.weights_sha256 = bundle.weights_sha256
        self._weights: Dict[str, Tuple[Tuple[int, ...], array]] = {
            name: (shape, array("f", vals)) for name, (shape, vals) in bundle.tensors.items()
        }

    def info(self) -> Dict[str, Any]:
        return {
            "name": self.bundle.name,
            "version": self.bundle.version,
            "architecture": ARCH_ID,
            "backend": self.backend,
            "dtype": self.dtype,
            "mlx_available": self.mlx_available,
            "fallback_used": self.fallback_used,
            "fallback_reason": self.fallback_reason,
            "total_params": self.total_params,
            "weights_sha256": self.weights_sha256,
        }

    def clear_cache(self) -> None:
        return None

    def _preprocess(self, rgb: List[List[List[float]]]) -> Optional[array]:
        data = array("f", [0.0]) * (INPUT_CHANNELS * WINDOW_SAMPLES)
        for r in range(NUM_ROIS):
            for c in range(NUM_RGB_CHANNELS):
                ch_idx = r * 3 + c
                m = sum(rgb[t][r][c] for t in range(WINDOW_SAMPLES)) / WINDOW_SAMPLES
                m = max(1.0, m)
                off = ch_idx * WINDOW_SAMPLES
                for t in range(WINDOW_SAMPLES):
                    v = rgb[t][r][c] / m - 1.0
                    if not math.isfinite(v):
                        return None
                    data[off + t] = v
        return data

    def _forward_validated(self, clean: List[List[List[float]]]) -> Tuple[Optional[List[float]], Optional[str]]:
        data = self._preprocess(clean)
        if data is None:
            return None, "non_finite_input"

        channels = INPUT_CHANNELS
        length = WINDOW_SAMPLES
        for layer in self.bundle.layers:
            ltype = layer["type"]
            if ltype == "conv1d":
                w_shape, w_arr = self._weights[layer["weight"]]
                out_c, in_c, k_sz = w_shape
                stride = int(layer.get("stride", 1))
                padding = int(layer.get("padding", 0))
                dilation = int(layer.get("dilation", 1))
                eff_k = (k_sz - 1) * dilation + 1
                out_len = (length + 2 * padding - eff_k) // stride + 1
                if out_len <= 0:
                    return None, "non_finite_score"
                bias_arr = self._weights[layer["bias"]][1] if layer.get("bias") else None
                out = array("f", [0.0]) * (out_c * out_len)
                for oc in range(out_c):
                    b_val = bias_arr[oc] if bias_arr is not None else 0.0
                    w_out_off = oc * in_c * k_sz
                    out_off = oc * out_len
                    for ot in range(out_len):
                        acc = b_val
                        base_t = ot * stride - padding
                        for ic in range(in_c):
                            x_in_off = ic * length
                            w_in_off = w_out_off + ic * k_sz
                            for k in range(k_sz):
                                it = base_t + k * dilation
                                if 0 <= it < length:
                                    acc += data[x_in_off + it] * w_arr[w_in_off + k]
                        if not math.isfinite(acc) or abs(acc) > FLOAT32_MAX_FINITE:
                            return None, "non_finite_score"
                        out[out_off + ot] = acc
                data = out
                channels = out_c
                length = out_len
            elif ltype == "gelu":
                out = array("f", [0.0]) * len(data)
                for i, v in enumerate(data):
                    c_arg = SQRT_2_OVER_PI * (v + 0.044715 * v * v * v)
                    y = 0.5 * v * (1.0 + math.tanh(c_arg))
                    if not math.isfinite(y):
                        return None, "non_finite_score"
                    out[i] = y
                data = out
            elif ltype == "relu":
                out = array("f", [0.0]) * len(data)
                for i, v in enumerate(data):
                    out[i] = v if v > 0.0 else 0.0
                data = out
            elif ltype == "silu":
                out = array("f", [0.0]) * len(data)
                for i, v in enumerate(data):
                    try:
                        y = v / (1.0 + math.exp(-v))
                    except OverflowError:
                        y = 0.0
                    if not math.isfinite(y):
                        return None, "non_finite_score"
                    out[i] = y
                data = out
            elif ltype == "tanh":
                out = array("f", [0.0]) * len(data)
                for i, v in enumerate(data):
                    y = math.tanh(v)
                    if not math.isfinite(y):
                        return None, "non_finite_score"
                    out[i] = y
                data = out
            elif ltype == "freq_head":
                break
            else:
                return None, "unsupported_layer"

        wave = [float(data[i]) for i in range(length)]
        if not all(math.isfinite(v) for v in wave):
            return None, "non_finite_score"
        return wave, None

    def forward_waveform(self, rgb: Any) -> Tuple[Optional[List[float]], Optional[str]]:
        """Run strict validation + float32 temporal_conv1d -> (600,) float32 list."""
        ok, err, clean = _validate_rgb_python(rgb)
        if not ok or clean is None:
            return None, err
        return self._forward_validated(clean)

    def estimate(self, rgb: Any, *, dtype: Any = "float32") -> Dict[str, Any]:
        """Full fail-closed inference: bounds -> AWB -> temporal_conv1d -> freq_head."""
        _assert_float32_dtype_spec(dtype, context="estimate.dtype")
        ok, err, clean = _validate_rgb_python(rgb)
        if not ok or clean is None:
            return {
                "ok": False,
                "accepted": False,
                "bpm": None,
                "reason": err,
                "snr_db": None,
                "wave": None,
                "trace": [],
                "backend": self.backend,
                "dtype": self.dtype,
            }
        if detect_awb_step_py(clean):
            return {
                "ok": True,
                "accepted": False,
                "bpm": None,
                "reason": "awb_step",
                "snr_db": None,
                "wave": None,
                "trace": [],
                "backend": self.backend,
                "dtype": self.dtype,
            }
        wave, f_err = self._forward_validated(clean)
        if wave is None:
            return {
                "ok": False,
                "accepted": False,
                "bpm": None,
                "reason": f_err or "non_finite_score",
                "snr_db": None,
                "wave": None,
                "trace": [],
                "backend": self.backend,
                "dtype": self.dtype,
            }
        head = freq_head_waveform(wave, use_numpy=False)
        accepted = bool(head["ok"] and head["bpm"] is not None)
        return {
            "ok": bool(head["ok"]),
            "accepted": accepted,
            "bpm": head["bpm"],
            "reason": head["reason"],
            "snr_db": head["snr_db"],
            "wave": wave,
            "trace": head["trace"] if accepted else [],
            "backend": self.backend,
            "dtype": self.dtype,
        }


# ---------- Float32-Locked Apple Silicon MLX Runner ----------


class MLXTemporalConv1DRunner:
    """Float32-locked NAX-TF32-safe Apple Silicon MLX temporal_conv1d runner."""

    def __init__(
        self,
        bundle: WeightBundle,
        *,
        device: str = "auto",
        dtype: Any = "float32",
    ) -> None:
        if not MLX_AVAILABLE or mx is None:
            raise RuntimeError("MLX is not installed; use create_runner(backend='auto') for pure-Python fallback")
        _assert_float32_dtype_spec(dtype, context="MLXTemporalConv1DRunner.dtype")
        if not isinstance(bundle, WeightBundle):
            raise TypeError("bundle must be a validated WeightBundle")

        self.bundle = bundle
        self.dtype = "float32"
        self.mlx_available = True
        self.mlx_version = MLX_VERSION
        self.fallback_used = False
        self.fallback_reason: Optional[str] = None
        self.total_params = bundle.total_params
        self.weights_sha256 = bundle.weights_sha256

        # Pre-transpose weights from (O, I, K) to MLX native (O, K, I) float32
        self._weights_oki_host: Dict[str, Any] = {}
        for name, (shape, vals) in bundle.tensors.items():
            if len(shape) == 3:
                oc, ic, ksz = shape
                if NUMPY_AVAILABLE and np is not None:
                    arr_oik = np.asarray(vals, dtype=np.float32).reshape(oc, ic, ksz)
                    arr_oki = np.ascontiguousarray(np.transpose(arr_oik, (0, 2, 1)), dtype=np.float32)
                    self._weights_oki_host[name] = arr_oki
                else:
                    oki = [
                        [
                            [vals[(o * ic + i) * ksz + k] for i in range(ic)]
                            for k in range(ksz)
                        ]
                        for o in range(oc)
                    ]
                    self._weights_oki_host[name] = oki
            else:
                self._weights_oki_host[name] = (
                    np.asarray(vals, dtype=np.float32) if (NUMPY_AVAILABLE and np is not None) else list(vals)
                )

        self._mx_weights: Dict[str, Any] = {}
        self.device: Any = None
        self.backend: str = "mlx_cpu_float32"
        self._init_device(device)

    def _bind_device(self, target_device: Any) -> None:
        assert mx is not None
        bound: Dict[str, Any] = {}
        with mx.stream(target_device):
            for name, host_w in self._weights_oki_host.items():
                w = mx.array(host_w, dtype=mx.float32)
                if w.dtype != mx.float32:
                    raise ValueError(f"Weight {name} failed float32 lock: got {w.dtype}")
                bound[name] = w
            mx.eval(*bound.values())
        self._mx_weights = bound
        self.device = target_device
        self.backend = "mlx_metal_float32" if target_device == mx.gpu else "mlx_cpu_float32"

    def _activate_cpu_fallback(self, reason: str) -> None:
        assert mx is not None
        self._bind_device(mx.cpu)
        self.fallback_used = True
        self.fallback_reason = reason

    def _init_device(self, device: str) -> None:
        assert mx is not None
        if device == "auto":
            if _metal_available():
                try:
                    self._bind_device(mx.gpu)
                except Exception as exc:
                    self._activate_cpu_fallback(f"metal_init_error:{type(exc).__name__}")
            else:
                self._activate_cpu_fallback("metal_unavailable")
        elif device in ("gpu", "metal"):
            if not _metal_available():
                raise RuntimeError("Metal GPU requested but unavailable")
            self._bind_device(mx.gpu)
        elif device == "cpu":
            self._bind_device(mx.cpu)
        else:
            raise ValueError(f"Unsupported MLX device: {device!r}")

    def info(self) -> Dict[str, Any]:
        return {
            "name": self.bundle.name,
            "version": self.bundle.version,
            "architecture": ARCH_ID,
            "backend": self.backend,
            "dtype": self.dtype,
            "mlx_available": True,
            "mlx_version": self.mlx_version,
            "fallback_used": self.fallback_used,
            "fallback_reason": self.fallback_reason,
            "total_params": self.total_params,
            "weights_sha256": self.weights_sha256,
        }

    def clear_cache(self) -> None:
        if mx is not None and self.device == mx.gpu:
            _clear_metal_cache()

    def _assert_weights_locked_f32(self) -> None:
        assert mx is not None
        for name, w in self._mx_weights.items():
            if w.dtype != mx.float32:
                raise ValueError(f"Runtime float32 lock violated on weight {name}: {w.dtype}")

    def _forward_on_device(self, x_nlc_host: Any, target_device: Any) -> Any:
        assert mx is not None
        self._assert_weights_locked_f32()
        with mx.stream(target_device):
            h = mx.array(x_nlc_host, dtype=mx.float32)
            if h.dtype != mx.float32:
                raise ValueError(f"Input tensor violated float32 lock: {h.dtype}")
            # Work in (L, C) for single-window inference with exact IEEE-754 float32
            # dilated conv1d reduction, avoiding silent TF32/NAX mantissa truncation
            # observed in MLX 0.33.0 mx.conv1d / mx.matmul on Apple M5 Max GPU.
            h = h[0]
            half = mx.array(0.5, dtype=mx.float32)
            one = mx.array(1.0, dtype=mx.float32)
            c_gelu = mx.array(SQRT_2_OVER_PI, dtype=mx.float32)
            k_gelu = mx.array(0.044715, dtype=mx.float32)
            zero = mx.array(0.0, dtype=mx.float32)

            for layer in self.bundle.layers:
                ltype = layer["type"]
                if ltype == "conv1d":
                    w = self._mx_weights[layer["weight"]]  # (C_out, K, C_in)
                    stride = int(layer.get("stride", 1))
                    padding = int(layer.get("padding", 0))
                    dilation = int(layer.get("dilation", 1))
                    k_sz = int(w.shape[1])
                    in_len = int(h.shape[0])
                    eff_k = (k_sz - 1) * dilation + 1
                    out_len = (in_len + 2 * padding - eff_k) // stride + 1
                    if out_len <= 0:
                        raise ValueError("Conv1D produced non-positive output length")
                    hp = mx.pad(h, [(padding, padding), (0, 0)]) if padding > 0 else h
                    end0 = out_len * stride
                    acc = mx.sum(hp[0:end0:stride, None, :] * w[None, :, 0, :], axis=-1)
                    for k in range(1, k_sz):
                        start = k * dilation
                        acc = acc + mx.sum(
                            hp[start : start + end0 : stride, None, :] * w[None, :, k, :],
                            axis=-1,
                        )
                    h = acc
                    if layer.get("bias") is not None:
                        h = h + self._mx_weights[layer["bias"]]
                    if h.dtype != mx.float32:
                        raise ValueError(f"Conv1D layer output violated float32 lock: {h.dtype}")
                elif ltype == "gelu":
                    h = half * h * (one + mx.tanh(c_gelu * (h + k_gelu * h * h * h)))
                    if h.dtype != mx.float32:
                        raise ValueError(f"GELU layer output violated float32 lock: {h.dtype}")
                elif ltype == "relu":
                    h = mx.maximum(h, zero)
                    if h.dtype != mx.float32:
                        raise ValueError(f"ReLU layer output violated float32 lock: {h.dtype}")
                elif ltype == "silu":
                    h = h * mx.sigmoid(h)
                    if h.dtype != mx.float32:
                        raise ValueError(f"SiLU layer output violated float32 lock: {h.dtype}")
                elif ltype == "tanh":
                    h = mx.tanh(h)
                    if h.dtype != mx.float32:
                        raise ValueError(f"Tanh layer output violated float32 lock: {h.dtype}")
                elif ltype == "freq_head":
                    break
                else:
                    raise ValueError(f"Unsupported layer type: {ltype!r}")

            y = h[:, 0]
            mx.eval(y)
            if y.dtype != mx.float32:
                raise ValueError(f"Output waveform violated float32 lock: {y.dtype}")
        if NUMPY_AVAILABLE and np is not None:
            return np.array(y, dtype=np.float32, copy=True)
        return [float(v) for v in y.tolist()]

    def forward_raw_mx_conv1d_diagnostic(self, rgb: Any, *, device: str = "gpu") -> Optional[Any]:
        """Diagnostic helper executing raw mx.conv1d to detect silent GPU TF32/NAX truncation."""
        assert mx is not None
        if NUMPY_AVAILABLE and np is not None:
            ok, _, clean = _validate_rgb_numpy(rgb)
        else:
            ok, _, clean = _validate_rgb_python(rgb)
        if not ok or clean is None:
            return None
        x_nlc = self._preprocess_to_nlc(clean)
        if x_nlc is None:
            return None
        target = mx.gpu if device == "gpu" else mx.cpu
        with mx.stream(target):
            h = mx.array(x_nlc, dtype=mx.float32)
            half = mx.array(0.5, dtype=mx.float32)
            one = mx.array(1.0, dtype=mx.float32)
            c_gelu = mx.array(SQRT_2_OVER_PI, dtype=mx.float32)
            k_gelu = mx.array(0.044715, dtype=mx.float32)
            zero = mx.array(0.0, dtype=mx.float32)
            for layer in self.bundle.layers:
                lt = layer["type"]
                if lt == "conv1d":
                    h = mx.conv1d(
                        h,
                        self._mx_weights[layer["weight"]],
                        stride=int(layer.get("stride", 1)),
                        padding=int(layer.get("padding", 0)),
                        dilation=int(layer.get("dilation", 1)),
                    )
                    if layer.get("bias") is not None:
                        h = h + self._mx_weights[layer["bias"]]
                elif lt == "gelu":
                    h = half * h * (one + mx.tanh(c_gelu * (h + k_gelu * h * h * h)))
                elif lt == "relu":
                    h = mx.maximum(h, zero)
                elif lt == "silu":
                    h = h * mx.sigmoid(h)
                elif lt == "tanh":
                    h = mx.tanh(h)
                elif lt == "freq_head":
                    break
            y = h[0, :, 0]
            mx.eval(y)
        return np.array(y, dtype=np.float32, copy=True) if (NUMPY_AVAILABLE and np is not None) else y.tolist()

    def _preprocess_to_nlc(self, arr_f64: Any) -> Optional[Any]:
        if NUMPY_AVAILABLE and np is not None:
            flat = arr_f64.reshape(WINDOW_SAMPLES, INPUT_CHANNELS)  # (600, 9), ch = r*3 + c
            means = np.maximum(1.0, flat.mean(axis=0, keepdims=True))
            norm = (flat / means - 1.0).astype(np.float32)
            if not bool(np.all(np.isfinite(norm))):
                return None
            return np.ascontiguousarray(norm[None, :, :], dtype=np.float32)
        means = [0.0] * INPUT_CHANNELS
        for t in range(WINDOW_SAMPLES):
            for r in range(NUM_ROIS):
                for c in range(NUM_RGB_CHANNELS):
                    means[r * 3 + c] += arr_f64[t][r][c]
        means = [max(1.0, m / WINDOW_SAMPLES) for m in means]
        out = [
            [
                _f32_scalar(arr_f64[t][r][c] / means[r * 3 + c] - 1.0)
                for r in range(NUM_ROIS)
                for c in range(NUM_RGB_CHANNELS)
            ]
            for t in range(WINDOW_SAMPLES)
        ]
        return [out]

    def _check_finite_wave(self, wave: Any) -> bool:
        if NUMPY_AVAILABLE and np is not None and isinstance(wave, np.ndarray):
            return bool(wave.shape == (WINDOW_SAMPLES,) and np.all(np.isfinite(wave)))
        return len(wave) == WINDOW_SAMPLES and all(math.isfinite(float(v)) for v in wave)

    def forward_waveform(self, rgb: Any) -> Tuple[Optional[Any], Optional[str]]:
        """Validate input and execute float32 MLX temporal_conv1d -> (600,) float32 waveform."""
        if NUMPY_AVAILABLE and np is not None:
            ok, err, clean = _validate_rgb_numpy(rgb)
        else:
            ok, err, clean = _validate_rgb_python(rgb)
        if not ok or clean is None:
            return None, err
        return self._forward_validated(clean)

    def _forward_validated(self, clean: Any) -> Tuple[Optional[Any], Optional[str]]:
        assert mx is not None
        x_nlc = self._preprocess_to_nlc(clean)
        if x_nlc is None:
            return None, "non_finite_input"
        if self.device == mx.gpu:
            try:
                wave = self._forward_on_device(x_nlc, mx.gpu)
            except Exception as exc:
                self._activate_cpu_fallback(f"metal_forward_error:{type(exc).__name__}")
                try:
                    wave = self._forward_on_device(x_nlc, mx.cpu)
                except Exception:
                    return None, "non_finite_score"
            else:
                if not self._check_finite_wave(wave):
                    self._activate_cpu_fallback("metal_non_finite_score")
                    wave = self._forward_on_device(x_nlc, mx.cpu)
        else:
            try:
                wave = self._forward_on_device(x_nlc, mx.cpu)
            except Exception:
                return None, "non_finite_score"

        if not self._check_finite_wave(wave):
            return None, "non_finite_score"
        return wave, None

    def estimate(self, rgb: Any, *, dtype: Any = "float32") -> Dict[str, Any]:
        """Full fail-closed MLX inference: bounds -> AWB -> MLX float32 conv1d -> freq_head."""
        _assert_float32_dtype_spec(dtype, context="estimate.dtype")
        if NUMPY_AVAILABLE and np is not None:
            ok, err, clean = _validate_rgb_numpy(rgb)
        else:
            ok, err, clean = _validate_rgb_python(rgb)
        if not ok or clean is None:
            return {
                "ok": False,
                "accepted": False,
                "bpm": None,
                "reason": err,
                "snr_db": None,
                "wave": None,
                "trace": [],
                "backend": self.backend,
                "dtype": self.dtype,
            }
        awb = detect_awb_step_np(clean) if (NUMPY_AVAILABLE and np is not None) else detect_awb_step_py(clean)
        if awb:
            return {
                "ok": True,
                "accepted": False,
                "bpm": None,
                "reason": "awb_step",
                "snr_db": None,
                "wave": None,
                "trace": [],
                "backend": self.backend,
                "dtype": self.dtype,
            }
        wave, f_err = self._forward_validated(clean)
        if wave is None:
            return {
                "ok": False,
                "accepted": False,
                "bpm": None,
                "reason": f_err or "non_finite_score",
                "snr_db": None,
                "wave": None,
                "trace": [],
                "backend": self.backend,
                "dtype": self.dtype,
            }
        head = freq_head_waveform(wave, use_numpy=NUMPY_AVAILABLE)
        accepted = bool(head["ok"] and head["bpm"] is not None)
        return {
            "ok": bool(head["ok"]),
            "accepted": accepted,
            "bpm": head["bpm"],
            "reason": head["reason"],
            "snr_db": head["snr_db"],
            "wave": wave.tolist() if (NUMPY_AVAILABLE and np is not None and isinstance(wave, np.ndarray)) else list(wave),
            "trace": head["trace"] if accepted else [],
            "backend": self.backend,
            "dtype": self.dtype,
        }


def create_runner(
    bundle: WeightBundle,
    *,
    backend: str = "auto",
    dtype: Any = "float32",
) -> MLXTemporalConv1DRunner | PurePythonConv1DRunner:
    """Create a float32-locked runner; transparently falls back to pure-Python if MLX is absent."""
    _assert_float32_dtype_spec(dtype, context="create_runner.dtype")
    if backend == "pure_python":
        return PurePythonConv1DRunner(bundle, dtype=dtype)
    if backend == "auto":
        if MLX_AVAILABLE:
            return MLXTemporalConv1DRunner(bundle, device="auto", dtype=dtype)
        return PurePythonConv1DRunner(bundle, dtype=dtype)
    if backend in ("mlx", "mlx_auto", "mlx_gpu", "mlx_metal", "mlx_cpu"):
        if not MLX_AVAILABLE:
            raise RuntimeError(f"Requested backend {backend!r} requires MLX, which is not installed")
        dev = "cpu" if backend == "mlx_cpu" else ("gpu" if backend in ("mlx_gpu", "mlx_metal") else "auto")
        return MLXTemporalConv1DRunner(bundle, device=dev, dtype=dtype)
    raise ValueError(f"Unsupported backend: {backend!r}")
