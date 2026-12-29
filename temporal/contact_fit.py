"""Private FIT only. Synchronized packet-index PPG, never raw 100 Hz samples."""
import argparse
import json

import av
import numpy as np

from expand import FIT, ROOT
from pulse import BPM, GRID, power
from verify_pairs import check


def targets():
    if FIT != [1, 2, 4, *range(6, 23), *range(33, 41)]:
        raise ValueError('FIT drift')
    rates, spectra, labels = [], {}, {}
    for rank in FIT:
        check(rank)
        with av.open(str(ROOT/f'{rank}.avi')) as video:
            rates.append(float(video.streams.video[0].average_rate))
        signal = np.load(ROOT/f'{rank}.npy', allow_pickle=False)
        if not np.isfinite(signal).all():
            raise ValueError('Nonfinite reference')
        for j in range(8):
            wave = np.interp(GRID + 20*j, np.arange(len(signal))/29.9, signal)
            p = power(wave)[BPM]
            if not np.isfinite(p).all() or p.sum() <= 0:
                raise ValueError('Invalid reference power')
            label = int(BPM[p.argmax()])
            labels[rank, j] = label
            if p[abs(BPM-label) <= 3].sum() >= .25*p.sum():
                bins = p[::3]
                spectra[rank, j] = bins/bins.sum()
    stats = dict(matched_packets=len(rates), distinct_header_rates=len(set(rates)),
                 min_header_hz=min(rates), max_header_hz=max(rates),
                 finite_nonflat=len(labels), concentrated=len(spectra))
    if len(spectra) < 180 or len({r for r, _ in spectra}) < 24:
        raise ValueError(f'Insufficient coherent references {stats}')
    return spectra, labels, stats


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--consent', action='store_true', required=True)
    parser.parse_args()
    print(json.dumps(targets()[2]))
