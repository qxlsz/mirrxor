#!/usr/bin/env python3
"""Export local MirrXor / BloodTorch .safetensors or .npz weights to browser float32 bundle.

Supports:
  - Frozen Pulse v0.4 35-element float32 ranker (`ranker` tensor of shape (35,))
  - BloodTorch sequential temporal Conv1D / Norm / Linear / FreqHead models (`--layers-json`)

Outputs either:
  - Split bundle: `<out_dir>/manifest.json` + `<out_dir>/weights.bin` (default)
  - Single JSON bundle: `<out_file>.json` (`--single-json`)

No private weights are bundled or committed by this tool.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

import numpy as np

FORMAT_ID = "mirrxor-browser-weights-v1"

_SAFETENSORS_DTYPES = {
    "F32": np.dtype("<f4"),
    "F64": np.dtype("<f8"),
    "F16": np.dtype("<f2"),
}


def load_safetensors_pure(path: Path) -> dict[str, np.ndarray]:
    """Minimal zero-dependency safetensors reader supporting F32/F64/F16 tensors."""
    raw = path.read_bytes()
    if len(raw) < 8:
        raise ValueError("Invalid safetensors file (too short)")
    header_len = struct.unpack("<Q", raw[:8])[0]
    if header_len == 0 or 8 + header_len > len(raw):
        raise ValueError("Invalid safetensors header length")
    header = json.loads(raw[8 : 8 + header_len].decode("utf-8"))
    data_start = 8 + header_len
    tensors: dict[str, np.ndarray] = {}
    for name, info in header.items():
        if name == "__metadata__":
            continue
        dtype_code = info["dtype"]
        if dtype_code not in _SAFETENSORS_DTYPES:
            raise ValueError(f"Unsupported safetensors dtype {dtype_code!r} for {name!r}")
        start, end = info["data_offsets"]
        buf = raw[data_start + start : data_start + end]
        arr = np.frombuffer(buf, dtype=_SAFETENSORS_DTYPES[dtype_code]).reshape(info["shape"])
        tensors[name] = np.ascontiguousarray(arr, dtype="<f4")
    return tensors


def load_checkpoint(path: Path) -> dict[str, np.ndarray]:
    suffix = path.suffix.lower()
    if suffix == ".safetensors":
        return load_safetensors_pure(path)
    if suffix == ".npz":
        with np.load(path, allow_pickle=False) as archive:
            return {k: np.ascontiguousarray(archive[k], dtype="<f4") for k in archive.files}
    raise ValueError(f"Expected .safetensors or .npz checkpoint, got {suffix!r}")


def export_bundle(
    source: Path,
    dest: Path,
    *,
    name: str | None = None,
    version: str = "0.4",
    architecture: str | None = None,
    layers_path: Path | None = None,
    single_json: bool = False,
) -> Path:
    tensors = load_checkpoint(source)
    if not tensors:
        raise ValueError("Checkpoint contains no tensors")

    for tname, arr in tensors.items():
        if arr.dtype != np.dtype("<f4"):
            arr = np.ascontiguousarray(arr, dtype="<f4")
            tensors[tname] = arr
        if not np.all(np.isfinite(arr)):
            raise ValueError(f"Tensor {tname!r} contains non-finite values (NaN/Inf)")

    layers = None
    if layers_path is not None:
        layers = json.loads(layers_path.read_text(encoding="utf-8"))
        if not isinstance(layers, list) or not layers:
            raise ValueError("--layers-json must contain a non-empty JSON list of layer specs")

    if architecture is None:
        if "ranker" in tensors and tensors["ranker"].shape == (35,) and layers is None:
            architecture = "v04_ranker"
        elif layers is not None:
            architecture = "temporal_conv1d"
        else:
            raise ValueError(
                "Could not infer architecture; provide --architecture and --layers-json for non-v0.4 models"
            )

    if architecture == "v04_ranker":
        if "ranker" not in tensors or tensors["ranker"].shape != (35,):
            raise ValueError("v04_ranker requires a 'ranker' tensor of shape (35,)")
    elif architecture == "temporal_conv1d":
        if not layers:
            raise ValueError("temporal_conv1d requires --layers-json")
    else:
        raise ValueError(f"Unsupported architecture: {architecture!r}")

    model_name = name or ("Pulse v0.4" if architecture == "v04_ranker" else source.stem)

    if single_json:
        dest.parent.mkdir(parents=True, exist_ok=True)
        manifest = {
            "format": FORMAT_ID,
            "architecture": architecture,
            "name": model_name,
            "version": version,
            "tensors": {
                tname: {
                    "shape": list(arr.shape),
                    "dtype": "float32",
                    "data": [float(v) for v in arr.ravel()],
                }
                for tname, arr in sorted(tensors.items())
            },
        }
        if layers is not None:
            manifest["layers"] = layers
        dest.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        return dest

    dest.mkdir(parents=True, exist_ok=True)
    bin_chunks: list[bytes] = []
    tensor_meta: dict[str, dict] = {}
    offset = 0
    for tname, arr in sorted(tensors.items()):
        raw = np.ascontiguousarray(arr, dtype="<f4").tobytes()
        tensor_meta[tname] = {
            "shape": list(arr.shape),
            "dtype": "float32",
            "byteOffset": offset,
            "byteLength": len(raw),
        }
        bin_chunks.append(raw)
        offset += len(raw)

    bin_bytes = b"".join(bin_chunks)
    weights_sha256 = hashlib.sha256(bin_bytes).hexdigest()
    (dest / "weights.bin").write_bytes(bin_bytes)

    manifest = {
        "format": FORMAT_ID,
        "architecture": architecture,
        "name": model_name,
        "version": version,
        "weights_file": "weights.bin",
        "weights_sha256": weights_sha256,
        "tensors": tensor_meta,
    }
    if layers is not None:
        manifest["layers"] = layers
    manifest_path = dest / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return manifest_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Input .safetensors or .npz checkpoint")
    parser.add_argument("dest", type=Path, help="Output directory (or .json file with --single-json)")
    parser.add_argument("--name", default=None, help="Display name for the model in MirrXor Settings")
    parser.add_argument("--version", default="0.4", help="Version tag")
    parser.add_argument("--architecture", choices=("v04_ranker", "temporal_conv1d"), default=None)
    parser.add_argument("--layers-json", type=Path, default=None, help="Layer graph JSON for temporal_conv1d")
    parser.add_argument("--single-json", action="store_true", help="Emit one self-contained .json bundle")
    args = parser.parse_args(argv)

    out = export_bundle(
        args.source,
        args.dest,
        name=args.name,
        version=args.version,
        architecture=args.architecture,
        layers_path=args.layers_json,
        single_json=args.single_json,
    )
    print(f"Exported browser float32 bundle -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
