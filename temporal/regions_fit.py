"""Read only local FIT recordings. Write diagnostic caches under .private."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
import re
import subprocess

import cv2
import numpy as np

from cache import CODECS
from expand import FIT, ROOT
from prepare import NAME, REV
import video
from verify_pairs import check


def inventory():
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('Split drift')
    meta = json.loads(subprocess.check_output([
        'curl', '-fsSL', '--retry', '3',
        f'https://huggingface.co/api/datasets/{NAME}/revision/{REV}?blobs=true']))
    files = {f['rfilename']: f for f in meta['siblings']}
    ids = sorted(m[1] for name in files if
                 (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', name)))
    if meta['sha'] != REV or len(ids) != 600:
        raise ValueError('Revision drift')
    return [(r, files[f'video/{ids[r-1]}_FullHDwebcam_after.avi']['lfs']['sha256'],
             files[f'ppg_sync_npy/mcd__{ids[r-1]}__after_front.npy']['lfs']['sha256'])
            for r in FIT]


def crop(rgb, box):
    if box is None:
        return np.full((3, 3), np.nan)
    x, y, a, b = box
    return np.array([cv2.mean(rgb[int(y+j*b):int(y+l*b), int(x+i*a):int(x+k*a)])[:3]
                     for i, j, k, l in video.REGIONS])


def overlap(a, b):
    lo = np.maximum(a[:2], b[:2])
    hi = np.minimum(a[:2]+a[2:], b[:2]+b[2:])
    area = np.maximum(hi-lo, 0).prod()
    return area / (a[2:].prod()+b[2:].prod()-area)


def extract(job):
    rank, avi, npy = job
    for suffix, expected in [('avi', avi), ('npy', npy)]:
        if hashlib.sha256((ROOT/f'{rank}.{suffix}').read_bytes()).hexdigest() != expected:
            raise ValueError('Input mismatch')
    check(rank)
    boxes, tracking = [], {}
    for codec in CODECS:
        source = codec == 'avi'
        path = ROOT/(f'{rank}.avi' if source else f'{rank}-{codec}.mp4')
        stream = video.frames(path, 29.9)
        stats = np.zeros((8, 4))
        shared = []
        with np.load(ROOT/f'{rank}-{codec}.npz') as cache:
            for j in range(8):
                colors, fixed, flags = [], [], set()
                for i in range(598):
                    t, color, reasons = next(stream)
                    # Read suspended generator state without changing frozen video.py.
                    state = stream.gi_frame.f_locals
                    rgb, box = state['rgb'], state['box']
                    index = j*598+i
                    assert t == index/29.9
                    if source:
                        boxes.append((rgb.shape, box))
                    shape, original = boxes[index]
                    assert shape == rgb.shape
                    flags.update(reasons)
                    colors.append(color if color is not None else np.full((3, 3), np.nan))
                    fixed.append(crop(rgb, original))
                    both = original is not None and box is not None
                    stats[j] += [original is not None, box is not None, both,
                                 overlap(original, box) if both else 0]
                np.testing.assert_equal(colors, cache[f'arr_{2*j}'])
                assert sorted(flags) == cache[f'arr_{2*j+1}'].tolist()
                if source:
                    np.testing.assert_equal(fixed, colors)
                    shared.append(sorted(flags))
                else:
                    shared.append(np.stack(fixed))
        stream.close()
        if source:
            original_flags = shared
        else:
            tracking[codec] = stats
            rows = []
            for region, reasons in zip(shared, original_flags):
                rows.extend([region, np.array(reasons, dtype=str)])
            np.savez(ROOT/f'{rank}-fixed{codec}.npz', *rows)
    np.savez(ROOT/f'{rank}-tracking.npz', **tracking)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--consent', action='store_true', required=True)
    parser.parse_args()
    if not __debug__:
        raise ValueError('Enable assertions')
    os.umask(0o077)
    with ProcessPoolExecutor(6) as workers:
        for count, _ in enumerate(workers.map(extract, inventory()), 1):
            print(count, 'verified', flush=True)
