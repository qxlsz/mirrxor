"""Private preparation only. Review the dataset card and consent scope first."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess

REV = 'bf59b3cd1414c2a510d83c3125f16bb87d469ebb'
NAME = 'kyegorov/mcd_rppg'
ROOT = Path('.private')
TRAIN = [1, 2, 4, *range(6, 23)]
TEST = list(range(23, 33))
REPLAY = [3, 5]


def fetch(pair):
    rank, key = pair
    for remote, ext in [(f'ppg_sync_npy/mcd__{key}__after_front.npy', 'npy'),
                        (f'video/{key}_FullHDwebcam_after.avi', 'avi')]:
        dest = ROOT / f'{rank}.{ext}'
        if not dest.exists():
            tmp = dest.with_suffix('.part')
            subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '150',
                            f'https://huggingface.co/datasets/{NAME}/resolve/{REV}/{remote}',
                            '-o', tmp], check=True)
            tmp.replace(dest)
    print('Fetched rank', rank, flush=True)
    return rank


def encode(rank):
    for crf in (28, 43):
        dest = ROOT / f'{rank}-{crf}.mp4'
        if dest.exists():
            continue
        tmp = dest.with_suffix('.part.mp4')
        subprocess.run(['ffmpeg', '-nostdin', '-y', '-v', 'error', '-i', ROOT / f'{rank}.avi',
                        '-an', '-frames:v', '4800', '-fps_mode', 'passthrough',
                        '-c:v', 'libx264', '-preset', 'fast', '-threads', '4',
                        '-crf', str(crf), tmp], check=True)
        tmp.replace(dest)
    print('Encoded rank', rank, flush=True)


if __name__ == '__main__':
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True)
    inventory = json.loads(subprocess.check_output([
        'curl', '-fsSL', f'https://huggingface.co/api/datasets/{NAME}/revision/{REV}']))
    ids = sorted(m[1] for f in inventory['siblings'] if
                 (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', f['rfilename'])))
    assert len(ids) == len(set(ids)) == 600
    with ThreadPoolExecutor(4) as downloads, ThreadPoolExecutor(3) as transcodes:
        jobs = [transcodes.submit(encode, i) for i in downloads.map(
            fetch, [(i, ids[i-1]) for i in TRAIN + TEST + REPLAY])]
        for job in jobs:
            job.result()
