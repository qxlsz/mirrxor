"""Experimental local plane-orthogonal-to-skin (POS) pulse estimate."""
import numpy as np

from . import features as signal
from .stream import StreamingDecoder


class POSDecoder(StreamingDecoder):
    def estimate(self, rgb):
        if np.isfinite(rgb).all():
            data = signal.features(rgb)
            # Pooled POS power, normalized over the search band. The private
            # ranker's absolute score thresholds do not apply to power fractions.
            scores = data[1][signal.BPM]
            values = signal.measurements(data, scores)
            if np.isfinite(scores).all() and np.isfinite(values).all():
                return signal._decide(values, signal.BASE_GATES), scores
        return (dict(bpm=None, quality=None, reasons=["non_finite_input"]),
                np.full(len(signal.BPM), np.nan))
