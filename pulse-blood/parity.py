"""Compare a local Blood binary to Pulse 0.3 without loading a model or video."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys

import numpy as np


def encode(rgb, coefficients):
    stream = io.StringIO()
    np.savetxt(stream, coefficients[None], delimiter=",")
    np.savetxt(stream, rgb.reshape(600, 9), delimiter=",")
    return stream.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("reference", type=Path, help="trusted Pulse 0.3 source directory")
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.reference.resolve()))
    from controls import fixture
    from pulse import GRID, estimate, features, resample

    cmd = [str(args.binary.resolve()), "--consent"]
    # Equal positive contributions exercise all groups without fitted parameters.
    probe = np.ones(35, dtype=np.float32)
    for kind in (60, 90, 120, "flat", "white", "smooth", "shared", 36, 39, 186, "jump"):
        rgb = fixture(123, kind)
        if kind == "jump":
            rgb[::14] += 60
        flags = set()
        x = resample(GRID, rgb, flags)
        expected = (estimate(features(x), probe) if x is not None else
                    dict(bpm=None, pos_bpm=None, reasons=sorted(flags), quality=0.0))
        data = encode(rgb, probe)
        result = json.loads(subprocess.check_output(cmd, input=data, text=True))
        print(kind, result)
        if result != expected:
            raise AssertionError((kind, expected, result))
        if kind in (60, 90, 120) and result["bpm"] != kind:
            raise AssertionError(kind)
        if kind in ("flat", "white", "smooth", "jump") and result["bpm"] is not None:
            raise AssertionError(kind)

    # Isolate every column on a noisy window with competing peaks.
    rgb = fixture(456, "shared")
    inputs = features(rgb)
    for column, one_hot in enumerate(np.eye(35, dtype=np.float32)):
        expected = estimate(inputs, one_hot)
        data = encode(rgb, one_hot)
        result = json.loads(subprocess.check_output(cmd, input=data, text=True))
        if result != expected:
            raise AssertionError((column, expected, result))
    print("35 individual column probes matched")

    header, samples = data.split("\n", 1)
    tail = samples.split(",", 1)[1]
    for argv, invalid in [
        (cmd[:1], data), (cmd, ""), (cmd, samples),
        (cmd, "nan," + data.split(",", 1)[1]),
        (cmd, header + "\nnan," + tail), (cmd, header + "\n256," + tail),
    ]:
        run = subprocess.run(argv, input=invalid, text=True, capture_output=True)
        if run.returncode != 2 or run.stdout:
            raise AssertionError(run)


if __name__ == "__main__":
    main()
