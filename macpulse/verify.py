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


def _measure(fn, repetitions):
    from time import perf_counter_ns
    for _ in range(5):
        fn()
    elapsed = []
    for _ in range(repetitions):
        start = perf_counter_ns()
        fn()
        elapsed.append((perf_counter_ns() - start) / 1e6)
    return np.percentile(elapsed, [50, 95]).round(6).tolist()


def _video_reference(kind, reference, weights):
    # Feed the original PyAV -> RGB -> video.frames -> v04.predict path.
    # Replace file access and Haar only. No file, codec or camera is involved.
    from contextlib import nullcontext
    from fractions import Fraction
    from unittest.mock import patch

    import video

    class Source:
        def decode(self, video=0):
            import av
            for i, frame in enumerate(synthetic_frames(kind)):
                sample = av.VideoFrame.from_ndarray(frame, format="bgr24")
                sample.time_base = Fraction(1, 30)
                sample.pts = i
                yield sample

    with patch.object(video.av, "open", return_value=nullcontext(Source())), \
            patch.object(video.cv2, "CascadeClassifier", return_value=FixedFace()):
        row, = reference.predict("synthetic.avi", weights)
    return row


def _stream(decoder, kind, expected):
    decoder.reset()
    decoder.detector = FixedFace()
    for i, frame in enumerate(synthetic_frames(kind)):
        result = decoder.push(frame, 100+i/30)
        if i < 599:
            assert result["bpm"] is None and result["reading_id"] == 0
    if kind == "flat":
        assert result["status"] == "frozen" and result["bpm"] is expected["bpm"] is None
        assert not result["trace"] and not result["scores"] and not decoder.batch
        return
    assert result["reading_id"] == 1 and len(result["trace"]) == 600
    assert result["window_start"] == 100 and result["window_end"] == 120
    assert len(result["rois"]) == 3
    assert result["bpm_axis"] == list(range(42, 181))
    assert len(result["scores"]) == 139
    assert result["bpm"] == expected["bpm"] == (90 if kind == 90 else None)
    assert result["status"] == ("accepted" if kind == 90 else "flat")
    assert result["status"] == ("+".join(expected["reasons"]) or "accepted")

    class NoFace:
        def detectMultiScale(self, *args, **kwargs):
            return []

    decoder.detector = NoFace()
    decoder.detect_at = 0
    assert decoder.push(frame, 120)["bpm"] is None
    assert decoder.push(frame, 121)["bpm"] is None
    assert decoder.reading["reading_id"] == 1 and not decoder.batch
    decoder.reset()
    assert not decoder.batch and not decoder.green and decoder.reading["bpm"] is None


def verify(folder):
    import sys
    from tempfile import TemporaryDirectory

    from gguf import GGUFReader
    import mlx.core as mx

    from .weights import SOURCE_SHA, export, load_weights

    # The frozen scripts import each other as top-level modules.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pulse"))
    import controls
    import v04
    import candidate

    src, dest = folder / "model.safetensors", folder / "model.gguf"
    weights = v04.load_model(folder)
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / "model.gguf"
        export(src, out)
        assert out.read_bytes() == dest.read_bytes()
        reader = GGUFReader(out)
        assert reader.get_field("general.architecture").contents() == v04.TYPE
        assert reader.get_field(v04.TYPE + ".source_sha256").contents() == SOURCE_SHA
        tensor, = reader.tensors
        assert tensor.name == "ranker" and tensor.data.dtype == np.float32
        np.testing.assert_array_equal(tensor.data, weights)
        for path in (src, dest):
            for index in (0, -1):
                blob = bytearray(path.read_bytes())
                blob[index] ^= 1
                damaged = Path(tmp) / ("bad" + path.suffix)
                damaged.write_bytes(blob)
                with np.testing.assert_raises(ValueError):
                    load_weights(damaged)
    decoders = [PulseDecoder(path) for path in (src, dest)]
    accepted = rejected = 0
    max_error = 0.
    for kind in ("flat", "white", "smooth", "shared", "mix30", "mix50", "mix60",
                 36, 39, 186, 60, 90, 120):
        for seed in range(20):
            if str(kind).startswith("mix"):
                mix = int(kind[3:])/100
                noise = controls.fixture(seed, "white")
                rgb = mix*noise[:, :1] + (1-mix)*noise
            else:
                rgb = controls.fixture(seed, kind)
            inputs = candidate.features(rgb)
            expected = v04.estimate(inputs, weights)
            assert expected["bpm"] == (kind if kind in (60, 90, 120) else None)
            if expected["bpm"] is None:
                rejected += 1
            else:
                accepted += 1
            matrix = v04.transform(inputs)[0]
            tilt = np.clip(v04.BPM / 90., .4, 1.5)
            baseline = (matrix @ weights) * tilt
            first, second = (decoder.estimate(rgb) for decoder in decoders)
            assert expected == first[0] == second[0], (kind, seed, expected, first, second)
            np.testing.assert_array_equal(first[1], second[1])
            np.testing.assert_allclose(first[1], baseline, atol=1e-6, rtol=0)
            max_error = max(max_error, float(abs(first[1]-baseline).max()))
    for kind in (90, "flat"):
        expected = _video_reference(kind, v04, weights)
        for decoder in decoders:
            _stream(decoder, kind, expected)
    device_info = mx.device_info if hasattr(mx, "device_info") else mx.metal.device_info
    return dict(device=device_info()["device_name"], default=str(mx.default_device()),
                metal=mx.metal.is_available(), accepted=accepted, rejected=rejected,
                max_score_error=max_error, stream_cases=4,
                ms_median_p95=dict(
                    numpy_rank=_measure(lambda: (matrix @ weights) * tilt, 500),
                    mlx_rank=_measure(lambda: decoder.rank(matrix), 500),
                    reference_window=_measure(
                        lambda: v04.estimate(candidate.features(rgb), weights), 100),
                    mlx_window=_measure(lambda: decoder.estimate(rgb), 100)))


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path(".private/macpulse"))
    if not __debug__:
        parser.error("Run without -O to enable assertions")
    print(json.dumps(verify(parser.parse_args().folder), indent=2))
