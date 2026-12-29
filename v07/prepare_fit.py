"""Local MCD FIT preparation only. Review consent and dataset terms first."""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
import os
import re
import subprocess

import sys
from itertools import islice
from unittest.mock import patch

import numpy as np
import video
from cache import CODECS
from prepare import ROOT
from expand import FIT
from prepare import NAME, REV, encode, fetch
from verify_pairs import check


def extract(pair):
    rank, codec = pair
    dest = ROOT / f"patch-{rank}-{codec}.npz"
    if dest.exists():
        return
    path = ROOT / (f"{rank}.avi" if codec == "avi" else f"{rank}-{codec}.mp4")
    cells = []
    for x, y, right, bottom in video.REGIONS:
        dx, dy = (right-x)/2, (bottom-y)/2
        cells.extend((x+i*dx, y+j*dy, x+(i+1)*dx, y+(j+1)*dy)
                     for j in range(2) for i in range(2))
    rows = []
    # Preserve the original v0.4 measurements alongside the ordered pixels.
    with patch.object(video, "REGIONS", video.REGIONS + cells):
        for _, _, batch in islice(video.windows(path, 29.9), 8):
            if len(batch) != 598:
                raise ValueError("Unexpected window")
            rows.append(np.stack([c if c is not None else np.full((15, 3), np.nan)
                                  for _, c, _ in batch]))
            rows.append(np.array(sorted(set().union(*(f for _, _, f in batch))), dtype=str))
    if len(rows) != 16:
        raise ValueError("Short recording")
    np.savez(dest, *rows)
    print("Cached", rank, codec, flush=True)


def prepare(pair):
    rank = fetch(pair)
    check(rank)
    encode(rank)
    return rank


if __name__ == '__main__':
    if sys.argv[1:] != ["--consent"] or REV != "bf59b3cd1414c2a510d83c3125f16bb87d469ebb":
        raise ValueError("Requires consent and pinned revision")
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError("Unexpected development split")
    os.umask(0o077)
    os.makedirs(".private", exist_ok=True)
    inventory = json.loads(subprocess.check_output([
        'curl', '-fsSL', f'https://huggingface.co/api/datasets/{NAME}/revision/{REV}']))
    ids = sorted(m[1] for f in inventory['siblings'] if
                 (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', f['rfilename'])))
    assert len(ids) == len(set(ids)) == 600
    with ThreadPoolExecutor(3) as pool, ProcessPoolExecutor(8) as caches:
        jobs = []
        for rank in pool.map(prepare, [(i, ids[i-1]) for i in FIT]):
            jobs.extend(caches.submit(extract, (rank, c)) for c in CODECS)
        for job in jobs:
            job.result()
