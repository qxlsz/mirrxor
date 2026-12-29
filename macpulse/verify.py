"""Synthetic checks only. No camera, downloads or participant data."""
from pathlib import Path

import numpy as np

from .decoder import PulseDecoder, REGIONS


class FixedFace:
    def detectMultiScale(self, *args, **kwargs):
        return np.array([[0, 0, 200, 200]])


def synthetic_frames(kind=90):
    """Yield 600 uint8 BGR frames. Use FixedFace instead of Haar on these blocks."""
    rng = np.random.default_rng(17)
    colors = rng.normal(0, .25, (600, 3, 3)) + [165., 122., 95.]
    if kind == "flat":
        colors[:] = [165., 122., 95.]
    elif isinstance(kind, int):
        wave = np.sin(2*np.pi*kind/60*np.arange(600)/30 + rng.uniform(0, 2*np.pi))
        colors += wave[:, None, None] * [.12, .55, .08]
    else:
        raise ValueError(kind)
    for sample in colors:
        frame = np.empty((200, 200, 3), np.uint8)
        frame[:] = [95, 122, 165]
        for rgb, region in zip(sample, REGIONS):
            x, y, x2, y2 = (int(v*200) for v in region)
            # Dither fractional intensities across pixels to preserve ROI means.
            patch = frame[y:y2, x:x2]
            patch[:] = np.floor(rgb[::-1])
            patch += (rng.random(patch.shape) < rgb[::-1] % 1).astype(np.uint8)
        yield frame
