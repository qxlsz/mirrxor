"""Run every framework on the synthetic pulse ranking task and write the results.

    .tools/venv/bin/python bench.py            # full run, writes results.json and RESULTS.md
    .tools/venv/bin/python bench.py --runs 1 --steps 20 --out out/smoke.json

Each trial is a fresh process with a scrubbed environment. Trials rotate over
the variants so slow drift of the machine spreads over all of them. Peak memory
is the resident set size the kernel reports for the finished child.
"""
import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

import report
import task

HERE = Path(__file__).resolve().parent
TOOLS = Path(os.environ.get('BLOOD_BENCH_TOOLS', HERE / '.tools'))
PYTHON = TOOLS / 'venv/bin/python'
BLOODTORCH_COMMIT = '64da953a8965aefc2c86ad137e99f692e350aa66'
VARIANTS = [
    ('numpy', 'analytic'),
    ('torch', 'cpu-1-thread'), ('torch', 'cpu-default-threads'), ('torch', 'cpu-compile'),
    ('torch', 'mps'), ('torch', 'cuda'),
    ('hemera', 'reference'), ('hemera', 'reference+compile'), ('hemera', 'parallel'),
    ('hemera', 'accelerate'), ('hemera', 'metal'), ('hemera', 'webgpu'),
    ('bloodtorch', 'cpu-tape'), ('bloodtorch', 'cuda'),
]


def clean_env(home, path=''):
    return dict(HOME=str(home), TMPDIR=str(TOOLS / 'tmp'), PATH=f'{path}:/usr/bin:/bin'.lstrip(':'))


def measured(command, env):
    """Runs one process. Returns output, exit code, seconds and its own peak RSS in bytes."""
    files = [TOOLS / 'tmp/stdout', TOOLS / 'tmp/stderr']
    began = time.perf_counter()
    pid = os.posix_spawn(command[0], command, env, file_actions=[
        (os.POSIX_SPAWN_OPEN, number, str(file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        for number, file in zip((1, 2), files)])
    _, status, usage = os.wait4(pid, 0)
    seconds = time.perf_counter() - began
    out, err = (file.read_text(errors='replace') for file in files)
    return out, err, os.waitstatus_to_exitcode(status), seconds, usage.ru_maxrss


def build_bloodtorch():
    """Copies the library next to the program, as upstream's verify/classifier.ps1 does, and compiles it."""
    source = TOOLS / 'blood-torch'
    commit = subprocess.run(['git', '-C', str(source), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    if commit != BLOODTORCH_COMMIT:
        raise SystemExit(f'BloodTorch is at {commit}, expected {BLOODTORCH_COMMIT}. Run setup.sh')
    work = TOOLS / 'build/bloodtorch'
    shutil.rmtree(work, ignore_errors=True)
    (work / 'lib').mkdir(parents=True)
    for file in sorted(source.glob('*.blood')):
        if file.name != 'workspace.blood' and not file.name.startswith('checks') and not file.name.endswith('_tests.blood'):
            shutil.copy(file, work / 'lib')
    shutil.copytree(HERE / 'bloodtorch', work / 'app')
    (work / 'workspace.blood').write_text('Workspace { members: ["lib","app"] }\n')
    blood = TOOLS / 'blood/blood'
    command = [str(blood), 'build', 'pulse_bench.main', '--release', '-o', 'pulse-bloodtorch']
    # A new HOME has no compiler cache, so the first build also prepares the standard library.
    home = TOOLS / 'tmp/cold-home'
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    times = {}
    for name in ('cold_cache_s', 'warm_cache_s'):
        (work / 'pulse-bloodtorch').unlink(missing_ok=True)
        began = time.perf_counter()
        done = subprocess.run(command, env=clean_env(home, blood.parent), cwd=work, capture_output=True, text=True)
        times[name] = round(time.perf_counter() - began, 3)
        if done.returncode or not (work / 'pulse-bloodtorch').exists():
            return None, dict(status='failed', reason=(done.stdout + done.stderr)[-600:])
    shutil.rmtree(home, ignore_errors=True)
    version = subprocess.run([str(blood), '--version'], env=clean_env(TOOLS / 'home', blood.parent),
                             capture_output=True, text=True).stdout.strip()
    return work / 'pulse-bloodtorch', dict(status='ok', compiler=version, commit=commit,
                                           binary_bytes=(work / 'pulse-bloodtorch').stat().st_size, **times)


def parse_bloodtorch(text, variant):
    """Turns the program's lines into the same record worker.py prints."""
    bits = lambda value: float(np.uint32(int(value)).view(np.float32))
    out = dict(framework='bloodtorch', variant=variant, status='ok', version='0.5.0', threads=1,
               step_ns=[], losses=[], grad=[], weights=[], parts=[])
    for line in text.splitlines():
        key, _, rest = line.partition(',')
        if key == 'step':
            _, value, *parts = rest.split(',')
            out['losses'].append(bits(value))
            out['parts'].append([int(p) for p in parts])       # copy inputs, forward, backward, update
            out['step_ns'].append(sum(out['parts'][-1]))
        elif key in ('grad', 'weight'):
            out['grad' if key == 'grad' else 'weights'].append(bits(rest.split(',')[1]))
        elif key in ('setup_ns', 'rss_setup', 'rss_end', 'total_ns'):
            out[key] = int(rest)
        elif key == 'cuda':
            out['cuda'] = rest
    return out


def trial(framework, variant, folder, steps, binary):
    if framework == 'bloodtorch':
        if binary is None:
            return dict(framework=framework, variant=variant, status='unavailable', reason='The program did not build')
        command = [str(binary), str(folder), str(task.ROWS), str(task.FEATURES), str(steps),
                   str(int(task.RATE.view(np.uint32))), str(int(task.PENALTY.view(np.uint32)))]
    else:
        command = [str(PYTHON), str(HERE / 'worker.py'), framework, variant, str(folder), str(steps)]
    out, err, code, seconds, rss = measured(command, clean_env(TOOLS / 'home'))
    if code:
        return dict(framework=framework, variant=variant, status='failed', reason=f'exit {code}: {(err or out)[-300:]}')
    if framework != 'bloodtorch':
        record = json.loads(out.strip().splitlines()[-1])
    else:
        record = parse_bloodtorch(out, variant)
        if variant == 'cuda':   # the library has no CUDA tensor on any host; this is its own refusal
            record = dict(framework=framework, variant=variant, status='unavailable', reason=record.get('cuda', 'no probe'))
    record.update(wall_s=seconds, peak_rss=rss)
    return record


def spread(values):
    return dict(median=statistics.median(values), min=min(values), max=max(values))


def summarize(records, idle, x, y, w0, labels, reference):
    """One row per variant from its repeated trials."""
    first = records[0]
    row = dict(framework=first['framework'], variant=first['variant'], status=first['status'], runs=len(records))
    if first['status'] != 'ok':
        row['reason'] = first['reason']
        return row
    steps = len(first['losses'])
    warm = [statistics.median(r['step_ns'][task.WARMUP:]) / 1e6 for r in records]
    weights = np.array(first['weights'])
    grad = np.array(first['grad'])
    exact_grad, exact_losses, exact_weights = reference['grad'], reference['losses'], reference['weights']
    final = task.loss(x, y, weights)
    row.update(
        version=first.get('version'), threads=first.get('threads'), steps=steps,
        warm_step_ms=spread(warm),
        first_step_ms=spread([r['step_ns'][0] / 1e6 for r in records]),
        setup_ms=spread([r['setup_ns'] / 1e6 for r in records]),
        wall_s=spread([r['wall_s'] for r in records]),
        peak_rss_mb=spread([r['peak_rss'] / 2**20 for r in records]),
        idle_wall_s=spread([r['wall_s'] for r in idle]),
        idle_peak_rss_mb=spread([r['peak_rss'] / 2**20 for r in idle]),
        # Do repeated processes produce the same FP32 losses and weights?
        repeatable=all(r['losses'] == first['losses'] and r['weights'] == first['weights'] for r in records),
        grad_max_abs_error=float(abs(grad - exact_grad).max()),
        grad_relative_error=float(np.linalg.norm(grad - exact_grad) / np.linalg.norm(exact_grad)),
        grad_cosine=float(grad @ exact_grad / np.linalg.norm(grad) / np.linalg.norm(exact_grad)),
        reported_first_loss=first['losses'][0],
        reported_last_loss=first['losses'][-1],
        reported_loss_max_relative_error=float(max(abs(a - b) / b for a, b in zip(first['losses'], exact_losses))),
        final_loss=final,                                   # float64 loss of the final FP32 weights
        final_loss_vs_reference=final / reference['final_loss'] - 1,
        final_loss_vs_optimum=final / reference['optimum_loss'] - 1,
        weights_max_abs_error=float(abs(weights - exact_weights).max()),
        within_2_bpm=task.within(x, weights, labels),
    )
    if 'compile_stats' in first:
        row['compile_stats'] = first['compile_stats']
    if 'parts' in first:
        names = ('copy_inputs', 'forward', 'backward', 'update')
        row['step_parts_ms'] = {n: statistics.median(statistics.median(p[i] for p in r['parts'][task.WARMUP:])
                                                     for r in records) / 1e6 for i, n in enumerate(names)}
    return row


def host():
    def sysctl(name):
        return subprocess.run(['/usr/sbin/sysctl', '-n', name], capture_output=True, text=True).stdout.strip()
    return dict(machine=platform.machine(), system=f'{platform.system()} {platform.mac_ver()[0]}',
                cpu=sysctl('machdep.cpu.brand_string'), cores=int(sysctl('hw.ncpu') or 0),
                performance_cores=int(sysctl('hw.perflevel0.physicalcpu') or 0),
                memory_gb=round(int(sysctl('hw.memsize') or 0) / 2**30), python=platform.python_version())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--runs', type=int, default=7)
    parser.add_argument('--steps', type=int, default=task.STEPS)
    parser.add_argument('--out', type=Path, default=HERE / 'results.json')
    args = parser.parse_args()
    if args.steps <= task.WARMUP:
        parser.error(f'Need more than {task.WARMUP} steps')
    (TOOLS / 'tmp').mkdir(parents=True, exist_ok=True)
    folder = HERE / 'out/fixture'
    digests = task.write(folder)
    x, y, w0 = task.read(folder)
    labels = task.generate()[3]
    losses, grad, weights = task.descend(x, y, w0, args.steps)
    optimum = task.solve(x, y)
    top, bottom = task.curvature(x)
    reference = dict(losses=losses, grad=grad, weights=weights, final_loss=task.loss(x, y, weights),
                     optimum_loss=task.loss(x, y, optimum))
    load = [os.getloadavg()[0]]
    binary, build = build_bloodtorch()
    print('BloodTorch build', build, flush=True)

    trials = {v: [] for v in VARIANTS}
    idle = {v: [] for v in VARIANTS}
    for run in range(args.runs):
        for framework, variant in VARIANTS:
            if trials[framework, variant] and trials[framework, variant][0]['status'] != 'ok':
                continue                                     # an unavailable backend stays unavailable
            record = trial(framework, variant, folder, args.steps, binary)
            trials[framework, variant].append(record)
            if record['status'] == 'ok':
                idle[framework, variant].append(trial(framework, variant, folder, 0, binary))
        print(f'run {run + 1}/{args.runs} done', flush=True)

    rows = [summarize(trials[v], idle[v], x, y, w0, labels, reference) for v in VARIANTS]
    results = dict(
        task=dict(rows=task.ROWS, features=task.FEATURES, windows=task.WINDOWS, ridge=task.RIDGE,
                  precision='float32', steps=args.steps, warmup_steps=task.WARMUP, rate=float(task.RATE),
                  penalty=float(task.PENALTY), seed=task.SEED, fixture_sha256=digests,
                  hessian_eigenvalues=[bottom, top]),
        reference=dict(first_loss=losses[0], final_loss=reference['final_loss'], optimum_loss=reference['optimum_loss'],
                       within_2_bpm=task.within(x, weights, labels), optimum_within_2_bpm=task.within(x, optimum, labels),
                       grad_norm=float(np.linalg.norm(grad)), sequential_fp32_first_loss=task.sequential_loss(x, y, w0)),
        host=dict(host(), load_average_start_end=[round(v, 1) for v in load + [os.getloadavg()[0]]]), runs=args.runs, bloodtorch_build=build, variants=rows)
    args.out.write_text(json.dumps(results, indent=1) + '\n')
    if args.out == HERE / 'results.json':
        (HERE / 'RESULTS.md').write_text(report.render(results))
    print(report.render(results))


if __name__ == '__main__':
    sys.exit(main())
