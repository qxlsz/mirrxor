"""Build private v0.4 inference staging or verify it against independent pins."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

CONTEXT = 'context_v04.py'
CODE = ('v04.py', 'candidate.py', 'pulse.py', 'video.py', 'requirements.txt')
MODEL = 'checkpoint/model.safetensors'
CONFIG = 'checkpoint/config.json'
FILES = (*CODE, MODEL, CONFIG, 'controls.json', 'metrics.json', 'provenance.json')
GROUPS = {'independent': 8, 'replay41': 8, 'replay23': 10}
CODECS = ('avi', '28', '43')
CONTROLS = ('independent_controls', 'replay_controls')
KINDS = 'flat white smooth shared mix30 mix50 mix60 36 39 186 60 90 120'.split()
FREEZE = ('v04.sha256', 'expanded.sha256', 'freeze.sha256')
PREFIX = '.private/v04/'
CHECK = Path(__file__).resolve().with_name('offline_check_v04.py')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def parse(blob):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), 'Duplicate JSON key')
        return result
    return json.loads(blob, object_pairs_hook=unique)


def read(path):
    require(not any(p.is_symlink() for p in (path, *path.parents)) and path.is_file(),
            'Missing or linked input: ' + str(path))
    return path.read_bytes()


def validate_record(record, digest):
    keys = {'candidate_sha256', 'freeze_sha256', 'metrics_sha256'}
    require(set(record) in (keys, keys | {'context_sha256'})
            and all(re.fullmatch('[0-9a-f]{64}', v) for v in record.values())
            and digest == record['candidate_sha256'], 'Wrong evaluation record or candidate')


def public_reports(data, context=False):
    keys = set(GROUPS) | set(CONTROLS)
    if context:
        keys.add('first_replay41')
    require(set(data) == keys, 'Wrong evaluation groups')
    public = {}
    for group, size in GROUPS.items():
        split = data[group]
        if context:
            split = dict(participants=size, excluded=0, codecs=split)
        require(split['participants'] == size and split['excluded'] == 0
                and set(split['codecs']) == set(CODECS), 'Unexpected split or exclusions')
        public[group] = {}
        for codec in CODECS:
            row = split['codecs'][codec]['v04']
            n, a, p, good, bad = (row[k] for k in
                                  ('total', 'accepted', 'people_with_output', 'within5', 'over10'))
            require(all(type(x) is int and x >= 0 for x in (n, a, p, good, bad))
                    and n == 8*size and p <= size and p <= a <= p*8
                    and good + bad <= a and row['coverage'] == a/n and row['yield5'] == good/n
                    and all(type(x) is int and x >= 0 for x in row['abstentions'].values())
                    and sum(row['abstentions'].values()) == n-a, 'Invalid v04 accounting')
            mae = row['mae']
            require((a <= 1 and mae is None) or
                    (a > 1 and type(mae) in (int, float) and math.isfinite(mae)
                     and 0 <= mae <= 125), 'Invalid MAE')
            # Omit nested diagnostics, rare outcomes and complementary counts.
            # Five contributors is a conservative reporting choice, not anonymity.
            summary = {'total': n, 'suppressed': True}
            # At most eight windows per person, so 33 abstentions require five people.
            if p >= 5 and n-a >= 33:
                summary = dict(total=n, accepted=a, coverage=a/n, mae=round(mae, 2))
            public[group][codec] = summary
    controls = {}
    for group in CONTROLS:
        require(set(data[group]) == set(KINDS), 'Missing or stale controls')
        controls[group] = {}
        for kind in KINDS:
            row = data[group][kind]['v04']
            positive = kind in ('60', '90', '120')
            require(set(row) == ({'total', 'accepted', 'mae'} if positive else {'total', 'accepted'})
                    and row['total'] == 100 and type(row['accepted']) is int
                    and 0 <= row['accepted'] <= 100, 'Invalid control')
            controls[group][kind] = row
    return public, controls


def frozen_inputs(source, record):
    expected = {'v04.sha256': record['freeze_sha256']}
    context = 'context_sha256' in record
    if context:
        expected['context.sha256'] = record['context_sha256']
    for name in (('context.sha256',) if context else ()) + FREEZE:
        blob = read(source/name)
        require(sha(blob) == expected.get(name), 'Freeze drift: ' + name)
        for line in blob.decode().splitlines():
            digest, key = line.split()
            require(re.fullmatch('[0-9a-f]{64}', digest)
                    and expected.setdefault(key, digest) == digest, 'Inconsistent freeze')
    # Never follow arbitrary manifest paths or read earlier private checkpoints.
    result = {}
    extra = (CONTEXT, 'evaluate_context.py') if context else ()
    for key in (*extra, *CODE, 'controls.py', 'compare_expanded.py', 'compare_v04.py', 'fit_v04.py',
                PREFIX + MODEL, PREFIX + CONFIG):
        blob = read(source/key)
        require(sha(blob) == expected.get(key), 'Unfrozen or stale: ' + key)
        if key in (*CODE, CONTEXT, 'controls.py'):
            require(read(source/PREFIX/key) == blob, 'Stale training copy: ' + key)
        if key in (*CODE, CONTEXT) or key.startswith(PREFIX):
            result[key.removeprefix(PREFIX)] = blob
    if context:
        config = parse(result[CONFIG])
        require(config['entrypoint'] == 'v04.py', 'Unexpected original entrypoint')
        config['entrypoint'] = CONTEXT
        result[CONFIG] = encoded(config)
    return result


def manifest(root):
    require(not root.is_symlink() and root.is_dir(), 'Invalid package directory')
    context = 'context_sha256' in parse(read(root/'provenance.json'))
    files = (*FILES, CONTEXT) if context else FILES
    paths = list(root.rglob('*'))
    require(not any(p.is_symlink() for p in paths)
            and {str(p.relative_to(root)) for p in paths} == set(files) | {'checkpoint', 'SHA256SUMS'},
            'Unexpected package layout')
    return ''.join(f'{sha(read(root/name))}  {name}\n' for name in sorted(files)).encode()


def verify(root, digest, manifest_sha256):
    sums = read(root/'SHA256SUMS')
    require(sha(sums) == manifest_sha256 and sums == manifest(root), 'Manifest mismatch')
    record = parse(read(root/'provenance.json'))
    validate_record(record, digest)
    entry = CONTEXT if 'context_sha256' in record else 'v04.py'
    config = parse(read(root/CONFIG))
    require(config == dict(model_type='mirrxor_pulse_v04', entrypoint=entry,
                           sha256=digest, window_seconds=20, sampling_hz=30,
                           search_bpm=[42, 180], output_bpm=[55, 165], training_people=27,
                           training_windows={'avi': 171, '28': 171, '43': 176})
            and sha(read(root/MODEL)) == digest, 'Wrong v04 checkpoint or config')
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(HOME=tmp, TMPDIR=tmp, HF_HUB_OFFLINE='1', OPENBLAS_NUM_THREADS='1',
                   OMP_NUM_THREADS='1', VECLIB_MAXIMUM_THREADS='1')
        subprocess.run([sys.executable, '-I', '-B', str(CHECK), str(root.resolve())],
                       cwd=tmp, env=env, check=True, timeout=180, capture_output=True)
    require(manifest(root) == sums == read(root/'SHA256SUMS'), 'Package changed during checks')


def build(source, metrics, record_path, root, digest):
    record = parse(read(record_path))
    validate_record(record, digest)
    raw = read(metrics)
    require(sha(raw) == record['metrics_sha256'], 'Stale metrics')
    public, controls = public_reports(parse(raw), 'context_sha256' in record)
    files = frozen_inputs(source, record)
    files.update({'metrics.json': encoded(public), 'controls.json': encoded(controls),
                  'provenance.json': encoded(record)})
    require(not root.resolve().is_relative_to(source.resolve()), 'Stage outside training tree')
    root.mkdir(mode=0o700, exist_ok=False)
    try:
        (root/'checkpoint').mkdir()
        for key, blob in files.items():
            (root/key).write_bytes(blob)
        path = root/'SHA256SUMS'
        path.touch()
        sums = manifest(root)
        path.write_bytes(sums)
        verify(root, digest, sha(sums))
        return sha(sums)
    except BaseException:
        shutil.rmtree(root)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ('build', 'verify'):
        sub = commands.add_parser(action)
        sub.add_argument('root', type=Path)
        sub.add_argument('--candidate-sha256', required=True)
        if action == 'build':
            for name in ('source', 'record', 'metrics'):
                sub.add_argument('--' + name, type=Path, required=True)
        else:
            sub.add_argument('--manifest-sha256', required=True)
    args = parser.parse_args()
    try:
        if args.action == 'build':
            print(build(args.source, args.metrics, args.record, args.root, args.candidate_sha256))
        else:
            verify(args.root, args.candidate_sha256, args.manifest_sha256)
            print('Offline v0.4 checks passed')
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.stderr.decode(errors='replace') or 'Offline verification failed')
