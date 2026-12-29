"""Load the optional PyTorch model only when requested."""

__all__ = ["RhythmFormer"]


def __getattr__(name):
    if name == "RhythmFormer":
        from .model import RhythmFormer
        return RhythmFormer
    raise AttributeError(name)
