"""Matched host-SGD workload. Run from clean staging, with task.py and rankcuda."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np
import task


def inputs():
    x, y, w, _ = task.generate()
    return dict(x=x, negative=-y[:, None], w=w[:, None],
                scale=np.float32(1 / task.ROWS), ridge=task.PENALTY)


def torch_worker(device):
    import torch
    torch.set_num_threads(1)
    torch.set_float32_matmul_precision("highest")
    if device == "cuda":
        if torch.cuda.device_count() != 1:
            raise RuntimeError("need one visible GPU")
        torch.cuda.reset_peak_memory_stats()
    tensors = [torch.from_numpy(np.asarray(v)) for v in inputs().values()]
    weights = tensors[2]
    times, losses = [], []
    for step in range(task.STEPS):
        start = time.perf_counter_ns()
        x, neg, w, scale, ridge = [v.to(device, copy=True) for v in tensors]
        w.requires_grad_()
        err = x @ w + neg
        loss = (err * err).sum() * scale + (w * w).sum() * ridge
        value = loss.item()
        loss.backward()
        g = w.grad.cpu()
        del x, neg, w, scale, ridge, err, loss
        weights.sub_(g * float(task.RATE))
        elapsed = time.perf_counter_ns() - start
        if not step:
            grad = g.flatten().tolist()
        times.append(elapsed)
        losses.append(value)
    return dict(times=times, losses=losses, grad=grad, weight=weights.flatten().tolist(),
                version=str(torch.__version__), cuda=torch.version.cuda,
                allocated_peak=torch.cuda.max_memory_allocated() if device == "cuda" else None)


def blood_result(output):
    result = dict(times=[], losses=[], grad=[], weight=[])
    for line in output.splitlines():
        kind, *fields = line.split(",")
        if kind == "step":
            result["times"].append(int(fields.pop(0)))
            kind = "losses"
        if kind not in ("losses", "grad", "weight") or len(fields) != 1:
            raise ValueError("unexpected Blood output")
        result[kind].append(float(np.uint32(fields[0]).view(np.float32)))
    return result


def check(result, reference):
    errors = {}
    for name, expected in zip(("losses", "grad", "weight"), reference):
        values = np.asarray(result.pop(name))
        if values.shape != np.shape(expected) or not np.isfinite(values).all():
            raise ValueError(name)
        errors[name] = float(np.max(abs(values - expected)))
        np.testing.assert_allclose(values, expected, atol=1e-5, rtol=1e-4)
    times = np.asarray(result.pop("times"))
    if times.shape != (task.STEPS,) or not np.all(times > 0):
        raise ValueError("invalid timings")
    warm = times[task.WARMUP:] / 1e6
    return dict(result, max_absolute_error=errors, median_ms=float(np.median(warm)),
                p95_ms=float(np.percentile(warm, 95)), first_ms=float(times[0]/1e6))


def measured(cmd, folder, gpu):
    import pynvml as nv
    # Device-wide high water sample including context, not allocator telemetry.
    baseline = nv.nvmlDeviceGetMemoryInfo(gpu).used
    peak = baseline
    with tempfile.TemporaryFile(mode="w+") as out, subprocess.Popen(
            cmd, cwd=folder, stdout=out) as child:
        try:
            until = time.monotonic() + 120
            while child.poll() is None:
                if time.monotonic() > until:
                    raise TimeoutError()
                peak = max(peak, nv.nvmlDeviceGetMemoryInfo(gpu).used)
                time.sleep(.002)
        finally:
            if child.poll() is None:
                child.kill()
        if child.returncode or peak <= baseline:
            raise RuntimeError("worker failed or no GPU memory sampled")
        out.seek(0)
        return out.read(), peak, baseline


def main():
    import argparse
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cpu-test", action="store_true")
    mode.add_argument("--only", choices=("torch", "blood"))
    args = parser.parse_args()
    x, y, w, _ = task.generate()
    ref = task.descend(x, y, w)
    if args.cpu_test:
        print(json.dumps(check(torch_worker("cpu"), ref)))
        return
    import pynvml as nv
    nv.nvmlInit()
    if nv.nvmlDeviceGetCount() != 1:
        raise RuntimeError("require exclusive single GPU")
    gpu = nv.nvmlDeviceGetHandleByIndex(0)
    print(json.dumps(dict(gpu=nv.nvmlDeviceGetName(gpu), driver=nv.nvmlSystemGetDriverVersion(),
                          steps=task.STEPS, warmup=task.WARMUP, seed=task.SEED)), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in inputs().items():
            data.tofile(Path(tmp) / name)
        for name, cmd, parse in [
            ("torch", [sys.executable, os.path.abspath(__file__), "--torch"], json.loads),
            ("blood", [str(Path("rankcuda").resolve())], blood_result),
        ]:
            if args.only and args.only != name:
                continue
            output, peak, baseline = measured(cmd, tmp, gpu)
            print(json.dumps(dict(check(parse(output), ref), framework=name,
                                  sampled_peak_bytes=peak, baseline_bytes=baseline)), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--torch"]:
        print(json.dumps(torch_worker("cuda")))
    else:
        main()
