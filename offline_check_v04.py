"""Isolated child process for package_v04. No training modules or recordings."""
import importlib.metadata
import json
from pathlib import Path
import runpy
import sys


def offline(event, args):
    if event.startswith(('socket.', 'subprocess.', 'os.system')):
        raise RuntimeError('Offline check denied ' + event)


sys.addaudithook(offline)
root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
for line in (root/'requirements.txt').read_text().splitlines():
    name, version = line.split('==')
    if importlib.metadata.version(name) != version:
        raise ValueError('Dependency drift: ' + name)

import cv2
import numpy as np
from safetensors.numpy import load
import candidate
import pulse
import v04
import video

context = (root/'context_v04.py').exists()
if context:
    import context_v04 as scorer
else:
    scorer = v04

for module in (candidate, pulse, v04, video, scorer):
    if Path(module.__file__).resolve().parent != root:
        raise ValueError('Nonlocal module')
weights = v04.load_model()
tensors = load((root/'checkpoint/model.safetensors').read_bytes())
if set(tensors) != {'ranker'} or weights.shape != (35,) or weights.dtype != np.float32:
    raise ValueError('Wrong tensor schema')
if not np.isfinite(weights).all() or not np.array_equal(weights, tensors['ranker']):
    raise ValueError('Invalid reload')


def fixture(seed, kind):
    # Mirror the frozen controls.fixture and compare_expanded.synthetic, without
    # importing either training dependencies or the old controls CLI.
    rng = np.random.default_rng(seed)
    rgb = np.zeros((600, 3, 3)) + [165., 122., 95.]
    if kind == 'flat':
        return rgb
    noise = rng.normal(size=rgb.shape)
    if kind == 'shared':
        noise = .8*noise[:, :1] + .2*noise
    if kind == 'smooth':
        noise = np.stack([np.convolve(v, np.ones(9)/3, 'same')
                          for v in noise.reshape(600, 9).T], 1).reshape(rgb.shape)
    if kind.isdigit():
        wave = np.sin(2*np.pi*int(kind)/60*pulse.GRID + rng.uniform(0, 2*np.pi))
        rgb += wave[:, None, None] * [.12, .55, .08]
    rgb += .25*noise
    if kind.startswith('mix'):
        share = int(kind[3:])/100
        rgb = share*rgb[:, :1] + (1-share)*rgb
    return rgb


def check_controls():
    reports = json.loads((root/'controls.json').read_text())
    for split, start in [('replay_controls', 10000), ('independent_controls', 11000)]:
        for kind, expected in reports[split].items():
            values = []
            features = [candidate.features(fixture(seed, kind)) for seed in range(start, start+100)]
            if context:
                rows = (r for i in range(0, 100, 8)
                        for r in scorer.sequence(features[i:i+8], weights, scorer.SETTINGS))
            else:
                rows = (v04.estimate(x, weights) for x in features)
            for row in rows:
                if (row['bpm'] is None) != (row['pos_bpm'] is None):
                    raise ValueError('Inconsistent abstention')
                if row['bpm'] is not None:
                    values.append(row['bpm'])
            actual = dict(total=100, accepted=len(values))
            if kind in ('60', '90', '120'):
                if values != [int(kind)]*100:
                    raise ValueError('Positive control failed')
                actual['mae'] = 0
            if actual != expected:
                raise ValueError('Control drift: ' + split + '/' + kind)


def check_cli():
    import contextlib
    import io
    path = Path.cwd()/'stripes.avi'
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 30, (240, 160))
    if not writer.isOpened():
        raise RuntimeError('MJPG writer unavailable')
    try:
        for rgb in fixture(123, '90'):
            frame = np.repeat(rgb[None, :, ::-1].astype('uint8'), 80, axis=1)
            writer.write(np.repeat(frame, 160, axis=0))
    finally:
        writer.release()
    sys.argv = [str(scorer.__file__), str(path)]
    error = io.StringIO()
    with contextlib.redirect_stderr(error):
        try:
            runpy.run_path(sys.argv[0], run_name='__main__')
        except SystemExit as exc:
            if exc.code != 2 or '--consent' not in error.getvalue():
                raise
        else:
            raise ValueError('Missing consent check')
    sys.argv.append('--consent')
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        runpy.run_path(sys.argv[0], run_name='__main__')
    rows = json.loads(output.getvalue())
    if not rows or rows != list(scorer.predict(path, weights)) or any(
            r['bpm'] is not None or r['pos_bpm'] is not None or 'face' not in r['reasons']
            for r in rows):
        raise ValueError('Synthetic video must abstain')


if context:
    single = candidate.features(fixture(21, '90'))
    if next(scorer.sequence([single], weights, scorer.SETTINGS))['bpm'] is not None:
        raise ValueError('A single window cannot corroborate itself')
check_cli()
check_controls()
