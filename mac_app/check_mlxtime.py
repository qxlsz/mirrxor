"""Run with the synthetic fixtures from 41641f7 on PYTHONPATH. See LOOP.md."""
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import cv2

from experiments.mlxtime.test_fresh import looped
from experiments.mlxtime.trial import ONSET, stream
from macpulse.decoder import PulseDecoder
from .test_loop import RANKER, capture_rows


def check(seed):
    cv2.setNumThreads(1)
    if seed is None:
        # Invert test_landed_app_forwards_them on the working capture module.
        frames = iter(looped(20))
        start = 630
    else:
        frames = (image for _, image, _, _ in stream("loop", seed))
        start = int(ONSET * 30)
    with patch("macpulse.decoder.load_weights", return_value=RANKER):
        rows = capture_rows(frames, PulseDecoder)
    if not any(r["bpm"] for r in rows[start-30:start]):
        raise AssertionError((seed, "missing positive control"))
    late = rows[start+17:]
    if not late or any(r["bpm"] is not None or r["status"] != "stale" or
                       r["window_end"] is not None or r["trace"] or r["scores"] for r in late):
        raise AssertionError((seed, "loop reached UI"))
    if any(r["reading_id"] != rows[start-1]["reading_id"] for r in rows[start:]):
        raise AssertionError((seed, "loop forwarded an evaluation"))
    return seed


if __name__ == "__main__":
    with ProcessPoolExecutor(2) as pool:
        print("Passed capture replay and seeds", list(pool.map(check, [None, *range(41000, 41020)])))
