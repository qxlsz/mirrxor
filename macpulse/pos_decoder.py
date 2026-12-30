"""Experimental local plane-orthogonal-to-skin (POS) pulse estimate."""
from . import features as signal
from .stream import StreamingDecoder


class POSDecoder(StreamingDecoder):
    def estimate(self, rgb):
        return signal.estimate_pos(rgb)
