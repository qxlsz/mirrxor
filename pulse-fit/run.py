"""Private Pulse 0.3 CPU fit, interchange and locked comparison."""
import argparse
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
from unittest.mock import patch

import numpy as np
from safetensors.numpy import save_file

HERE = Path(__file__).resolve().parent
REF = HERE.parent / 'pulse'
sys.path.insert(0, str(REF))
import controls
import evaluate
import pulse
import train
from prepare import TRAIN, TEST, REPLAY
from stress import EXTRA

ROOT = HERE.parent / '.private'
FIT = ROOT / 'fit'
SCORE = ROOT / 'score'
OUT = ROOT / 'checkpoint'
RECORD = np.dtype([('label', '<u8'), ('x', '<f8', (139, 35))])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    manifest = REF / 'freeze.sha256'
    if digest(manifest) != '8d5849c436682814c0addde9313639345396d46b7a2dd5b95a744d6fd6483533':
        raise ValueError('reference manifest changed')
    for line in manifest.read_text().splitlines():
        sha, name = line.split()
        if name != 'model.safetensors' and digest(REF / name) != sha:
            raise ValueError(name)


def encode(rows, stream):
    for _, _, _, label, inputs, _ in rows:
        x = inputs[0]
        if x.shape != (139, 35):
            raise ValueError('feature shape')
        stream.write(struct.pack('<Q', label))
        stream.write(x.astype('<f8', copy=False).tobytes())


def parse(data):
    w = np.array(data.strip().split(b','), dtype=np.float32)
    if w.shape != (35,) or not np.isfinite(w).all():
        raise ValueError('invalid checkpoint')
    return w


def save(folder, data, rows):
    w = parse(data)
    (folder / 'ranker.csv').write_bytes(data)
    model = folder / 'model.safetensors'
    save_file({'ranker': w}, model)
    config = json.loads((REF / 'config.json').read_text())
    config['training_windows'] = Counter(r[1] for r in rows)
    config['training_people'] = len({r[0] for r in rows})
    config['sha256'] = digest(model)
    (folder / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
    if not np.array_equal(pulse.load_model(folder), parse((folder / 'ranker.csv').read_bytes())):
        raise ValueError('checkpoint reload mismatch')
    return w


def timed(cmd):
    # macOS time reports bytes. Both processes read the same packed design.
    with (OUT / 'design.bin').open('rb') as stream:
        start = time.perf_counter()
        p = subprocess.run(['/usr/bin/time', '-l', *cmd], stdin=stream,
                           capture_output=True, check=True)
    rss = next(int(s.split()[0]) for s in p.stderr.splitlines() if b'maximum resident' in s)
    print(Path(cmd[0]).name, round(time.perf_counter()-start, 4), 's', rss, 'bytes RSS')
    return p.stdout


def freeze():
    paths = [FIT, SCORE, HERE / 'main.blood', Path(__file__).resolve(),
             REF / 'evaluate.py', REF / 'stress.py',
             *(OUT / f for f in ('ranker.csv', 'model.safetensors', 'config.json'))]
    return {str(p.relative_to(HERE.parent)): digest(p) for p in paths}


def fit():
    OUT.mkdir(mode=0o700)
    start = time.perf_counter()
    rows = [r for r in train.examples(TRAIN) if r[4] is not None]
    config = json.loads((REF / 'config.json').read_text())
    if (Counter(r[1] for r in rows) != config['training_windows'] or
            len({r[0] for r in rows}) != config['training_people']):
        raise ValueError('unexpected development cache')
    with (OUT / 'design.bin').open('wb') as stream:
        encode(rows, stream)
    print('preprocessing seconds', time.perf_counter()-start)
    for _ in range(3):
        data = timed([FIT, '--consent'])
        ref = timed([sys.executable, '-B', __file__, 'baseline', '--consent'])
        baseline = np.frombuffer(ref, '<f4')
        if not np.array_equal(parse(data), baseline):
            raise ValueError('fit differs from local Python refit')
    w = save(OUT, data, rows)
    print('max coefficient difference', abs(w-baseline).max(),
          'exact', int((w == baseline).sum()), 'of 35')
    print('development prediction differences',
          sum(pulse.estimate(r[4], w) != pulse.estimate(r[4], baseline) for r in rows))
    if digest(OUT / 'model.safetensors') != config['sha256'] or not np.array_equal(w, baseline):
        raise ValueError('fit differs from frozen model or local Python refit')
    (OUT / 'freeze.json').write_text(json.dumps(freeze(), indent=2))
    print('freeze', digest(OUT / 'freeze.json'))


def compare(rgb, data, expected, counts):
    stream = io.BytesIO()
    stream.write(data.strip() + b'\n')
    np.savetxt(stream, rgb.reshape(600, 9), delimiter=',')
    got = json.loads(subprocess.check_output([SCORE, '--consent'], input=stream.getvalue()))
    counts['checked'] += 1
    counts['different'] += got != expected
    for k in expected:
        counts[k] += got[k] != expected[k]
    return got['bpm']


def check_split(ranks, extra, w, data):
    counts = Counter()
    # Capture the actual resampled window before feature extraction.
    def capture(x):
        capture.rgb = x
        return pulse.features(x)
    with patch.object(train, 'features', capture), patch.object(train, 'CODECS', train.CODECS+extra):
        for _, _, _, _, inputs, _ in train.examples(ranks):
            if inputs is not None:
                compare(capture.rgb, data, pulse.estimate(inputs, w), counts)
            else:
                counts['upstream'] += 1
    print('CLI', dict(counts), flush=True)
    return counts['different'], evaluate.evaluate(ranks, w, extra)


def check():
    if json.loads((OUT / 'freeze.json').read_text()) != freeze():
        raise ValueError('freeze changed')
    w = pulse.load_model(OUT)
    data = (OUT / 'ranker.csv').read_bytes()
    if digest(OUT / 'model.safetensors') != json.loads((REF / 'config.json').read_text())['sha256']:
        raise ValueError('unexpected weights')
    new_diff, new = check_split(TEST, (), w, data)
    replay_diff, replay = check_split(REPLAY, EXTRA, w, data)
    results = dict(new=new, replay=replay)
    print('aggregate match', results == json.loads((REF / 'results.json').read_text()))
    for split, codecs in results.items():
        for codec, r in codecs.items():
            print(split, codec, r['accepted'], r['total'], r['errors']['pulse']['mae'] if r['errors'] else None)
    counts = Counter()
    for kind in ('flat', 'white', 'smooth', 'shared', 36, 39, 186, 60, 90, 120):
        accepted = []
        for seed in range(9000, 9100):
            rgb = controls.fixture(seed, kind)
            expected = pulse.estimate(pulse.features(rgb), w)
            bpm = compare(rgb, data, expected, counts)
            if bpm is not None:
                accepted.append(bpm)
        print(kind, len(accepted), np.mean(abs(np.array(accepted)-kind))
              if accepted and isinstance(kind, int) else '')
    print('controls', dict(counts))
    if new_diff or replay_diff or counts['different'] or results != json.loads((REF / 'results.json').read_text()):
        raise ValueError('control or aggregate drift')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['fit', 'baseline', 'check'])
    parser.add_argument('--consent', required=True, action='store_true')
    args = parser.parse_args()
    if args.action == 'baseline':
        records = np.frombuffer(sys.stdin.buffer.read(), RECORD)
        rows = [(0, '', 0, int(r['label']), (r['x'],), []) for r in records]
        sys.stdout.buffer.write(train.fit(rows).astype('<f4').tobytes())
    else:
        verify()
        (fit if args.action == 'fit' else check)()
