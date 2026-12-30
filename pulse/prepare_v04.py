"""Prepare the independent group only after verifying the frozen model."""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
import os
import re
import subprocess

from cache import CODECS, extract
from compare_v04 import TEST, verify
from prepare import NAME, REV, encode, fetch
from verify_pairs import check


def prepare(pair):
    rank = fetch(pair)
    check(rank)
    encode(rank)
    return rank


if __name__ == '__main__':
    os.umask(0o077)
    verify()
    inventory = json.loads(subprocess.check_output([
        'curl', '-fsSL', f'https://huggingface.co/api/datasets/{NAME}/revision/{REV}']))
    ids = sorted(m[1] for f in inventory['siblings'] if
                 (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', f['rfilename'])))
    assert len(ids) == len(set(ids)) == 600
    with ThreadPoolExecutor(3) as pool, ProcessPoolExecutor(8) as caches:
        jobs = []
        for rank in pool.map(prepare, [(i, ids[i-1]) for i in TEST]):
            jobs.extend(caches.submit(extract, (rank, c)) for c in CODECS)
        for job in jobs:
            job.result()
