"""Private, fixed-shape CPU export. Run from the repository root."""
import os
import sys
import time
from pathlib import Path

import numpy as np
import onnx
import torch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import mirrxor
from rhythmformer.rrsda import _grid2seq, _seq2grid


def routed(query, key, value, scale, region_graph, region_size, **kwargs):
    # All heads share the same routes. Gather directly along regions to avoid
    # materializing the enormous broadcast tensors of GatherElements in WASM.
    size = tuple(map(int, region_size))
    heads = int(region_graph.shape[1])
    q, t, h, w = _grid2seq(query, size, heads)
    routes = region_graph[0, 0].flatten()

    def select(x):
        x = _grid2seq(x, size, heads)[0]
        return x.index_select(2, routes).reshape(1, heads, q.shape[2], -1, x.shape[-1])

    attention = ((q * scale) @ select(key).transpose(-1, -2)).softmax(-1)
    return _seq2grid(attention @ select(value), t, h, w, size), attention


if __name__ == "__main__":
    os.umask(0o077)
    torch.set_num_threads(4)
    model = mirrxor.load_model()
    out = root / ".private" / "rhythm.onnx"
    x = torch.randn((1, 160, 3, 128, 128))
    for layer in model.modules():
        if hasattr(layer, "attn_fn"):
            layer.attn_fn = routed
    torch.onnx.export(model, x, str(out), opset_version=17, dynamo=False,
                      input_names=["frames"], output_names=["wave"])
    onnx.checker.check_model(str(out))
    print(out, out.stat().st_size)
    if "--parity" in sys.argv:
        # Use the untouched reference implementation on an authorized fixture.
        import itertools
        frames = np.stack([f for _, f in itertools.islice(
            mirrxor.crop_stream(out.parent / "sample1.avi"), 600)])
        model = mirrxor.load_model()
        start = time.perf_counter()
        ref = mirrxor.waveform(model, frames)
        print("Python seconds", time.perf_counter() - start)
        frames.tofile(out.with_suffix(".rgb"))
        np.savetxt(out.with_suffix(".txt"), ref)
