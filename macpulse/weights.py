"""Strictly local v0.4 ranker. Export with python -m macpulse.weights SRC DEST."""
import argparse
import hashlib
from pathlib import Path
import struct

import numpy as np
from safetensors.numpy import load

SOURCE_SHA = "bb462c2e874836ea2586222c3cbe80c4e6b9f4c6714c86438db1c4b128d1531a"
RANKER_SHA = "f626bc9e96fff9479ca7c1052a9f12f2b7d1cc47d777b454bdcd3179c126a85d"


def _string(value):
    b = value.encode()
    return struct.pack("<Q", len(b)) + b


def _header():
    # Canonical little-endian GGUF v3. One F32 vector, default 32-byte alignment.
    metadata = {"general.architecture": "mirrxor_pulse_v04",
                "mirrxor_pulse_v04.source_sha256": SOURCE_SHA}
    header = struct.pack("<4sIQQ", b"GGUF", 3, 1, len(metadata))
    for key, value in metadata.items():
        header += _string(key) + struct.pack("<I", 8) + _string(value)
    header += _string("ranker") + struct.pack("<IQIQ", 1, 35, 0, 0)
    return header + bytes(-len(header) % 32)


def load_weights(path):
    path = Path(path)
    with path.open("rb") as f:
        data = f.read(4097)
    if path.suffix == ".safetensors":
        if hashlib.sha256(data).hexdigest() != SOURCE_SHA:
            raise ValueError("Expected frozen Pulse v0.4 safetensors")
        weights = load(data)["ranker"]
    elif path.suffix == ".gguf":
        # Accept exactly our export schema, including extent, metadata and offset.
        header = _header()
        if not data.startswith(header) or len(data) != len(header) + 140:
            raise ValueError("Invalid Pulse v0.4 GGUF header or size")
        weights = np.frombuffer(data, "<f4", offset=len(header))
    else:
        raise ValueError("Expected .gguf or .safetensors")
    if (weights.shape != (35,) or weights.dtype != np.float32
            or hashlib.sha256(weights.tobytes()).hexdigest() != RANKER_SHA):
        raise ValueError("Invalid Pulse v0.4 ranker")
    return weights


def export(source, dest):
    if Path(source).suffix != ".safetensors" or Path(dest).suffix != ".gguf":
        raise ValueError("Use a .safetensors input and a new .gguf output")
    payload = _header() + load_weights(source).tobytes()
    with Path(dest).open("xb") as f:
        f.write(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("dest")
    args = parser.parse_args()
    export(args.source, args.dest)
