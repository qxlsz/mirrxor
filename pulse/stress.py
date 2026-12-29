"""Remux and re-encode pilot CRF 28 to test robustness to missing bitrate and re-export."""
from concurrent.futures import ProcessPoolExecutor
import os
import subprocess

import av
from cache import extract
from prepare import ROOT, REPLAY

EXTRA = ('remux', 'repeat')


def stress(pair):
    rank, variant = pair
    source = ROOT / f'{rank}-28.mp4'
    # The cache names all transcoded videos .mp4. PyAV probes the format.
    dest = ROOT / f'{rank}-{variant}.mp4'
    options = (['-c:v', 'copy', '-f', 'matroska'] if variant == 'remux' else
               ['-c:v', 'libx264', '-preset', 'fast', '-threads', '4', '-crf', '18'])
    subprocess.run(['ffmpeg', '-nostdin', '-y', '-v', 'error', '-i', source,
                    '-an', '-fps_mode', 'passthrough', *options, dest], check=True)
    if variant == 'remux':
        with av.open(str(dest)) as video:
            assert not video.streams.video[0].bit_rate
    extract(pair)


if __name__ == '__main__':
    os.umask(0o077)
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(stress, [(r, v) for r in REPLAY for v in EXTRA]))
