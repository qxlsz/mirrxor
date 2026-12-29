"""Check packet counts without evaluating signals."""
import av
import numpy as np
from expand import ALL, ROOT


def check(rank):
    labels = np.load(ROOT / f'{rank}.npy', mmap_mode='r', allow_pickle=False)
    with av.open(str(ROOT / f'{rank}.avi')) as video:
        packets = sum(bool(p.size) for p in video.demux(video=0))
    if labels.shape != (packets,) or not 5100 < packets < 5500:
        raise ValueError('Pair size mismatch')


if __name__ == '__main__':
    for rank in ALL:
        check(rank)
    print(len(ALL), 'matched pairs')
