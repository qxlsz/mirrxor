"""Rebuild the pinned 28-participant MCD FIT cache + non-skin bg sidecars into a private directory.

Fetches ONLY the 28 FIT ranks at pinned revision bf59b3cd1414c2a510d83c3125f16bb87d469ebb,
verifies every source file size and digest, transcodes CRF 28 and 43, extracts the unchanged
15-ROI regional face patch caches (`patch-{rank}-{codec}.npz`) alongside deterministic non-skin
outer-margin background sidecars (`bg-{rank}-{codec}.npz`), and deletes the raw videos immediately.
Holdouts are never requested.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import subprocess

import bg_extract
from cache import CODECS
from expand import FIT
import prepare
import prepare_fit
import verify_pairs

API = f'https://huggingface.co/api/datasets/{prepare.NAME}'


def curl(*args, stdin=None):
    return json.loads(subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '60', *args],
                                     input=stdin, capture_output=True, check=True).stdout)


def sources(key):
    return {'npy': f'ppg_sync_npy/mcd__{key}__after_front.npy',
            'avi': f'video/{key}_FullHDwebcam_after.avi'}


def fit_keys():
    index = curl(f'{API}/revision/{prepare.REV}')
    ids = sorted(m[1] for f in index['siblings'] if
                 (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', f['rfilename'])))
    if index['sha'] != prepare.REV or len(ids) != 600 or len(set(ids)) != 600:
        raise ValueError('Unexpected dataset revision or index')
    return {rank: ids[rank - 1] for rank in FIT}


def recorded(keys):
    paths = [p for key in keys.values() for p in sources(key).values()]
    rows = curl('-H', 'Content-Type: application/json', '--data-binary', '@-',
                f'{API}/paths-info/{prepare.REV}', stdin=json.dumps(dict(paths=paths)).encode())
    if sorted(r['path'] for r in rows) != sorted(paths):
        raise ValueError('Missing source record')
    return {r['path']: (r['size'], r['lfs']['oid'] if r.get('lfs') else 'git:' + r['oid']) for r in rows}


def verify(path, expected):
    size, digest = expected
    git = digest.startswith('git:')
    h = sha1(b'blob %d\0' % size) if git else sha256()
    with path.open('rb') as f:
        while block := f.read(1 << 20):
            h.update(block)
    if path.stat().st_size != size or h.hexdigest() != digest[4 * git:]:
        raise ValueError('Source digest mismatch')


def _set_root(root):
    root = Path(root)
    prepare.ROOT = root
    prepare_fit.ROOT = root
    verify_pairs.ROOT = root
    return root


def one(job):
    rank, key, expected, root_str = job
    root = _set_root(root_str)
    ready = ((root / f'{rank}.npy').exists()
             and all((root / f'patch-{rank}-{c}.npz').exists()
                     and (root / f'bg-{rank}-{c}.npz').exists() for c in CODECS))
    if ready:
        return rank
    prepare_fit.fetch((rank, key))
    for ext, path in sources(key).items():
        verify(root / f'{rank}.{ext}', expected[path])
    prepare_fit.check(rank)
    prepare_fit.encode(rank)
    for codec in CODECS:
        patch_dest = root / f'patch-{rank}-{codec}.npz'
        bg_dest = root / f'bg-{rank}-{codec}.npz'
        if not (patch_dest.exists() and bg_dest.exists()):
            src_video = root / (f'{rank}.avi' if codec == 'avi' else f'{rank}-{codec}.mp4')
            bg_extract.extract_video(src_video, patch_dest, bg_dest)
            print('Cached', rank, codec, flush=True)
    for name in (f'{rank}.avi', f'{rank}-28.mp4', f'{rank}-43.mp4'):
        p = root / name
        if p.exists():
            p.unlink()
    return rank


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--consent', required=True, action='store_true')
    parser.add_argument('--root', type=Path, default=None)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    if prepare.REV != 'bf59b3cd1414c2a510d83c3125f16bb87d469ebb':
        raise SystemExit('Unexpected pinned revision')
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise SystemExit('Unexpected development split')
    root = _set_root(args.root or os.environ.get('V14_FIT_ROOT') or prepare.ROOT)
    os.umask(0o077)
    os.nice(10)
    root.mkdir(parents=True, exist_ok=True)
    keys = fit_keys()
    expected = recorded(keys)
    with ProcessPoolExecutor(max(1, min(args.workers, 4))) as pool:
        done = list(pool.map(one, [(r, keys[r], expected, str(root)) for r in FIT]))
    print(len(done), 'FIT participants (patches + bg sidecars) ready in', root,
          '— digests and packet counts verified')


if __name__ == '__main__':
    main()
