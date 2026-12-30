"""Rebuild the pinned MCD FIT cache with the v07 loader's own functions, two workers at most.

Run from a private source checkout with PYTHONPATH=pulse:v07 after reviewing consent and
dataset terms. Only the 28 FIT ranks are fetched. The public file index is held in memory to
map those ranks to file names, as in v07/prepare_fit.py. Nothing outside FIT is requested,
stored or printed. Each source file must match the size and digest recorded at the revision.
"""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha1, sha256
import json
import os
import re
import subprocess
import sys

from cache import CODECS
from expand import FIT
import prepare_fit
from prepare import NAME, REV, ROOT

API = f'https://huggingface.co/api/datasets/{NAME}'


def curl(*args, stdin=None):
    return json.loads(subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '60', *args],
                                     input=stdin, capture_output=True, check=True).stdout)


def sources(key):
    return {'npy': f'ppg_sync_npy/mcd__{key}__after_front.npy',
            'avi': f'video/{key}_FullHDwebcam_after.avi'}


def fit_keys():
    index = curl(f'{API}/revision/{REV}')
    ids = sorted(m[1] for f in index['siblings'] if
                 (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', f['rfilename'])))
    if index['sha'] != REV or len(ids) != 600 or len(set(ids)) != 600:
        raise ValueError('Unexpected dataset revision or index')
    return {rank: ids[rank-1] for rank in FIT}


def recorded(keys):
    """Size and digest of the FIT files only, as recorded at the pinned revision."""
    paths = [p for key in keys.values() for p in sources(key).values()]
    rows = curl('-H', 'Content-Type: application/json', '--data-binary', '@-',
                f'{API}/paths-info/{REV}', stdin=json.dumps(dict(paths=paths)).encode())
    if sorted(r['path'] for r in rows) != sorted(paths):
        raise ValueError('Missing source record')
    return {r['path']: (r['size'], r['lfs']['oid'] if r.get('lfs') else 'git:'+r['oid']) for r in rows}


def verify(path, expected):
    size, digest = expected
    git = digest.startswith('git:')
    h = sha1(b'blob %d\0' % size) if git else sha256()
    with path.open('rb') as f:
        while block := f.read(1 << 20):
            h.update(block)
    if path.stat().st_size != size or h.hexdigest() != digest[4*git:]:
        raise ValueError('Source digest mismatch')


def one(job):
    rank, key, expected = job
    if all((ROOT/f'patch-{rank}-{c}.npz').exists() for c in CODECS):
        return rank
    prepare_fit.fetch((rank, key))
    for ext, path in sources(key).items():
        verify(ROOT/f'{rank}.{ext}', expected[path])
    prepare_fit.check(rank)
    prepare_fit.encode(rank)
    for codec in CODECS:
        prepare_fit.extract((rank, codec))
    for name in (f'{rank}.avi', f'{rank}-28.mp4', f'{rank}-43.mp4'):
        (ROOT/name).unlink()   # keep only the contact trace and the regional colour cache
    return rank


def main():
    if sys.argv[1:] != ['--consent'] or REV != 'bf59b3cd1414c2a510d83c3125f16bb87d469ebb':
        raise SystemExit('Requires consent and the pinned revision')
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise SystemExit('Unexpected development split')
    os.umask(0o077)
    os.nice(10)
    ROOT.mkdir(exist_ok=True)
    keys = fit_keys()
    expected = recorded(keys)
    with ProcessPoolExecutor(2) as pool:
        done = list(pool.map(one, [(r, keys[r], expected) for r in FIT]))
    print(len(done), 'FIT participants ready, digests and packet counts verified')


if __name__ == '__main__':
    main()
