"""Runnable example of the ratchet adapter contract. Invented numbers, no relation to any recording.

    python3 ratchet/example_adapter.py [--variant copy|better|moving] train --work W --lock ID
    python3 ratchet/example_adapter.py [--variant copy|better|moving] eval  --work W --lock ID

`train` writes one checkpoint file per fold model and nothing else. `eval`
reads them, never writes them, and writes W/pairs.json in the locked
v07-pairs/1 schema with the candidate estimate in the column named `v07`.
A real adapter keeps the same two commands and files. `copy` repeats v0.4,
`better` also corrects its large errors, `moving` breaks the contract by
rewriting a checkpoint during eval.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'temporal_audit'))
import test_v07  # noqa: E402  synthetic paired rows laid out to the tracked v0.4 counts

MODELS = ('fold0', 'fold1', 'fold2', 'fold3', 'full')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--variant', choices=['copy', 'better', 'moving'], default='copy')
    parser.add_argument('stage', choices=['train', 'eval'])
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--lock', required=True)
    args = parser.parse_args(argv)
    folder = args.work/'checkpoints'
    if args.stage == 'train':
        folder.mkdir(parents=True)
        for name in MODELS:
            (folder/f'{name}.bin').write_bytes(f'synthetic {args.variant} {name}\n'.encode())
        return 0
    data = test_v07.pairs()
    freeze = data['freeze']
    freeze.update(model='synthetic example', lock=args.lock, start_sha256=None,
                  commit=subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                        check=True).stdout.strip())
    for name in MODELS:
        freeze['folds'][name]['checkpoint_sha256'] = hashlib.sha256((folder/f'{name}.bin').read_bytes()).hexdigest()
    if args.variant != 'copy':
        for row in data['windows']:
            if row['usable'] and row['v04'] is not None and abs(row['v04']-row['label']) > 10:
                row['v07'] = row['label']
    if args.variant == 'moving':
        (folder/'full.bin').write_bytes(b'rewritten after scoring\n')
    (args.work/'pairs.json').write_text(json.dumps(data, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
