"""Run from pulse/ in a fresh private workspace after reviewing MCD permissions."""
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
import json
import os
import re
import subprocess

from cache import CODECS, extract
from prepare import NAME, REV, ROOT, TEST, TRAIN, encode, fetch

FIT = TRAIN + list(range(33, 41))
FRESH = list(range(41, 49))
REPLAY = TEST
ALL = FIT + FRESH + REPLAY
assert len(set(ALL)) == len(ALL) == 46


if __name__ == '__main__':
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True)
    inventory = json.loads(subprocess.check_output([
        'curl', '-fsSL', f'https://huggingface.co/api/datasets/{NAME}/revision/{REV}']))
    ids = sorted(m[1] for f in inventory['siblings'] if
                 (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', f['rfilename'])))
    assert len(ids) == len(set(ids)) == 600
    with ThreadPoolExecutor(5) as downloads, ThreadPoolExecutor(3) as transcodes, ProcessPoolExecutor(8) as caches:
        jobs = []
        signals = []
        for rank in downloads.map(fetch, [(i, ids[i-1]) for i in ALL]):
            jobs.append((rank, transcodes.submit(encode, rank)))
            while jobs and (jobs[0][1].done() or len(jobs) >= 5):
                i, job = jobs.pop(0)
                job.result()
                signals.extend(caches.submit(extract, (i, c)) for c in CODECS)
        for i, job in jobs:
            job.result()
            signals.extend(caches.submit(extract, (i, c)) for c in CODECS)
        for signal in signals:
            signal.result()
