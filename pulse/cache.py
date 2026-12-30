"""Keep all intermediate signals in private storage."""
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
import os
import sys

import numpy as np
from prepare import ROOT, TRAIN, TEST, REPLAY
from video import windows

CODECS = ('avi', '28', '43')


def extract(pair):
    rank, codec = pair
    dest = ROOT / f'{rank}-{codec}.npz'
    if dest.exists():
        return
    path = ROOT / (f'{rank}.avi' if codec == 'avi' else f'{rank}-{codec}.mp4')
    assert path.exists(), path
    rows = []
    for start, end, batch in islice(windows(path, 29.9), 8):
        assert len(batch) == 598
        rows.append(np.stack([c if c is not None else np.full((3, 3), np.nan)
                              for _, c, _ in batch]))
        rows.append(np.array(sorted(set().union(*(f for _, _, f in batch))), dtype=str))
    assert len(rows) == 16
    np.savez(dest, *rows)
    print('Cached', rank, codec, flush=True)


if __name__ == '__main__':
    os.umask(0o077)
    assert sys.argv[1:] in (["train"], ["test"])
    ranks = TRAIN if sys.argv[1] == 'train' else TEST + REPLAY
    with ProcessPoolExecutor(6) as pool:
        list(pool.map(extract, [(r, c) for r in ranks for c in CODECS]))
