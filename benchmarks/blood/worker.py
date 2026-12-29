"""One framework, one variant, one process. Prints a single JSON object.

    python worker.py <numpy|torch|hemera> <variant> <fixture dir> <steps>

Every variant runs the same FP32 graph from the same files:

    r = X @ w - y;  loss = mean(r * r) + sum(w * w) * PENALTY
    backward;  w -= RATE * grad   (the framework's plain SGD)

A step is timed from clearing gradients to the finished update and includes
reading the loss back to the host, which also forces device work to finish.
The first gradient and the final weights are read outside the warm steps.
A backend the host cannot run reports status "unavailable" with the error.
"""
import json
import resource
import sys
import time

clock = time.perf_counter_ns
began = clock()

import numpy as np  # noqa: E402

import task  # noqa: E402


def peak():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # bytes on macOS


def run_numpy(variant, x, y, w0, steps, out):
    """Control without autograd: the analytic gradient in FP32."""
    if variant != 'analytic':
        raise LookupError(f'Unknown NumPy variant {variant}')
    w = w0.copy()
    rate, ridge, rows = task.RATE, np.float32(task.RIDGE), np.float32(task.ROWS)
    yield dict(version=np.__version__, threads=None)
    for _ in range(steps):
        r = x @ w - y
        value = float(np.mean(r * r) + (w @ w) * task.PENALTY)
        g = np.float32(2) / rows * (x.T @ r + ridge * w)
        out.setdefault('grad', g.tolist())
        w -= rate * g
        yield value
    out['weights'] = w.tolist()


def run_torch(variant, x, y, w0, steps, out):
    import torch
    device, threads, compiled = 'cpu', None, False
    if variant == 'cpu-1-thread':
        threads = 1
    elif variant == 'cpu-compile':
        compiled = True
    elif variant == 'mps':
        if not torch.backends.mps.is_available():
            raise LookupError(f'MPS unavailable, built {torch.backends.mps.is_built()}')
        device = 'mps'
    elif variant == 'cuda':
        if not torch.cuda.is_available():
            raise LookupError('CUDA unavailable: ' + ('no NVIDIA device' if torch.backends.cuda.is_built()
                                                      else 'this PyTorch build has no CUDA support'))
        device = 'cuda'
    elif variant != 'cpu-default-threads':
        raise LookupError(f'Unknown PyTorch variant {variant}')
    if threads:
        torch.set_num_threads(threads)
    xt = torch.from_numpy(x).to(device)
    yt = torch.from_numpy(y.reshape(-1, 1)).to(device)
    w = torch.tensor(w0.reshape(-1, 1), device=device, requires_grad=True)
    penalty = float(task.PENALTY)
    assert xt.dtype == yt.dtype == w.dtype == torch.float32

    def objective(w):
        r = xt @ w - yt
        return (r * r).mean() + (w * w).sum() * penalty

    if compiled:
        objective = torch.compile(objective)
    optimizer = torch.optim.SGD([w], lr=float(task.RATE))
    yield dict(version=torch.__version__, threads=torch.get_num_threads(), device=device)
    for step in range(steps):
        optimizer.zero_grad()
        loss = objective(w)
        loss.backward()
        value = loss.item()
        if step == 0:
            out['grad'] = w.grad.detach().cpu().numpy().ravel().tolist()
        optimizer.step()
        yield value
    out['weights'] = w.detach().cpu().numpy().ravel().tolist()


def run_hemera(variant, x, y, w0, steps, out):
    import hemera as hm
    name, compiled = variant.removesuffix('+compile'), variant.endswith('+compile')
    if name not in hm.available_backends():
        raise LookupError(f'Backend {name} unavailable, this build offers {hm.available_backends()}')
    xt = hm.from_buffer(x.tobytes(), dtype=hm.float32, shape=x.shape)
    yt = hm.from_buffer(y.tobytes(), dtype=hm.float32, shape=(len(y), 1))
    w = hm.from_buffer(w0.tobytes(), dtype=hm.float32, shape=(len(w0), 1), requires_grad=True)
    penalty = float(task.PENALTY)
    assert xt.dtype == yt.dtype == w.dtype == hm.float32

    def objective(w):
        r = xt @ w - yt
        return (r * r).mean() + (w * w).sum() * penalty

    if compiled:
        objective = hm.compile(objective)
    optimizer = hm.optim.SGD([w], lr=float(task.RATE))
    yield dict(version=hm.__version__, threads=None, backends=list(hm.available_backends()))
    with hm.backend(name):
        for step in range(steps):
            optimizer.zero_grad()
            loss = objective(w)
            loss.backward()
            value = loss.item()
            if step == 0:
                out['grad'] = np.array(w.grad.tolist()).ravel().tolist()
            optimizer.step()
            yield value
    out['weights'] = np.array(w.tolist()).ravel().tolist()
    if compiled:
        out['compile_stats'] = str(objective.stats)     # the compiler's own counters


def main(framework, variant, folder, steps):
    out = dict(framework=framework, variant=variant, status='ok', python=sys.version.split()[0])
    try:
        x, y, w0 = task.read(folder)
        mark = clock()
        loop = dict(numpy=run_numpy, torch=run_torch, hemera=run_hemera)[framework](variant, x, y, w0, steps, out)
        out.update(next(loop))                      # import and tensor setup happen here
        out.update(setup_ns=clock() - mark, rss_setup=peak(), step_ns=[], losses=[], weights=w0.tolist())
        while True:
            mark = clock()
            try:
                value = next(loop)
            except StopIteration:                   # final weights are read here, outside any step
                break
            out['step_ns'].append(clock() - mark)
            out['losses'].append(value)
    except Exception as error:  # an unavailable backend is a result, not a crash
        out.update(status='unavailable', reason=f'{type(error).__name__}: {str(error).splitlines()[0][:300]}')
    out.update(rss_end=peak(), total_ns=clock() - began)
    print(json.dumps(out))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]))
