"""MirrXor v0.2. Offline RhythmFormer and POS comparison."""
import argparse
import hashlib
import io
import json
from pathlib import Path

import av
import cv2
import numpy as np
import torch

import mirror
from rhythmformer import RhythmFormer

CHECKPOINT = Path(__file__).resolve().parent / ".private/PURE_cross_RhythmFormer.pth"
SHA256 = "42a7afdcd711dace8730981f8e5712477717bf1031ea404831915457892e4f7e"


def load_model(path=CHECKPOINT):
    if path.stat().st_size != 13487297:
        raise ValueError("Unexpected RhythmFormer file length")
    blob = path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != SHA256:
        raise ValueError("RhythmFormer checksum mismatch")
    state = torch.load(io.BytesIO(blob), map_location="cpu", weights_only=True)
    model = RhythmFormer()
    model.load_state_dict({k.removeprefix("module."): v for k, v in state.items()}, strict=True)
    return model.eval()


@torch.inference_mode()
def waveform(model, frames):
    # Four chunks span the full 20 s, with a linear crossfade at each join.
    x = frames.astype(np.float32)
    x -= x.mean()
    x /= max(x.std(), 1e-6)
    signal = np.zeros(600)
    for start in (0, 147, 293, 440):
        chunk = torch.from_numpy(x[start:start+160]).permute(0, 3, 1, 2)[None]
        wave = model(chunk)[0].numpy().astype(float)
        wave -= wave.mean()
        if not np.isfinite(wave).all() or wave.std() < 1e-6:
            return None
        wave /= wave.std()
        if start:
            overlap = end - start
            weight = np.arange(1, overlap + 1) / (overlap + 1)
            wave[:overlap] = weight*wave[:overlap] + (1-weight)*signal[start:end]
        end = start + 160
        signal[start:end] = wave
    return signal


def crop_stream(path):
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    origin = prev = box = None
    with av.open(str(path.resolve()), options={"protocol_whitelist": "file"}) as video:
        for frame in video.decode(video=0):
            if origin is None:
                origin = frame.time
            t = frame.time - origin
            window = int(t // 20)
            if window != prev:
                box = None
                prev = window
            rgb = frame.to_ndarray(format="rgb24")
            if box is None:
                faces = detector.detectMultiScale(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY),
                                                 1.15, 5, minSize=(64, 64))
                if len(faces) == 1:
                    x, y, w, h = faces[0]
                    box = (slice(max(0, y-h//4), y+h+h//4), slice(max(0, x-w//4), x+w+w//4))
            crop = None if box is None else cv2.resize(rgb[box], (128, 128), interpolation=cv2.INTER_AREA)
            yield t, crop


def estimate(model, start, end, batch, crops):
    spectra, quality, flags = mirror.analyze(start, end, batch)
    row = dict(start_s=start, end_s=round(end, 5), bpm=None, pos_bpm=None,
               quality=None, pos_quality=quality, reasons=list(flags), pos_reasons=flags)
    if spectra is not None:
        row["pos_bpm"] = int(mirror.BPM[spectra[:, 0].argmax()])
    # Keep structural gates and pooled POS amplitude, allow independent spectral quality.
    if flags and flags != ["insufficient_signal"]:
        return row
    grid = start + np.arange(600)/30
    if flags:
        times, colors = zip(*[(t, c.mean(0)) for t, c, _ in batch if c is not None])
        rgb = np.stack([np.interp(grid, times, c) for c in np.array(colors).T], axis=1)
        if mirror.pos(rgb).std() < .0001:
            return row
    valid = [(t, c) for t, c in crops if c is not None]
    if not valid or valid[0][0] - start > .21:
        row["reasons"] = ["missing_crop"]
        return row
    times, images = zip(*valid)
    indices = np.rint(np.interp(grid, times, np.arange(len(times)))).astype(int)
    trace = waveform(model, np.stack([images[i] for i in indices]))
    if trace is None:
        row["reasons"] = ["flat_prediction"]
        return row
    power = mirror.power(trace)
    row["quality"] = float(np.convolve(power, np.ones(7), "valid").max()/max(power.sum(), 1e-14))
    row["reasons"] = [] if row["quality"] >= .18 else ["insufficient_signal"]
    if not row["reasons"]:
        row["bpm"] = int(mirror.BPM[power.argmax()])
    return row


def predict(path, model):
    crops = crop_stream(path)
    for start, end, batch in mirror.windows(path):
        images = []
        for t, _, _ in batch:
            stamp, image = next(crops, (None, None))
            if stamp != t:
                raise ValueError("Decoder timestamp mismatch")
            images.append((t, image))
        yield estimate(model, start, end, batch, images)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--consent", required=True, action="store_true",
                        help="Confirm authorization and consent for pulse analysis")
    args = parser.parse_args()
    if not args.video.is_file() or args.video.suffix.lower() not in {".avi", ".mp4", ".webm", ".mov"}:
        parser.error("Provide a local video")
    try:
        torch.set_num_threads(4)
        rows = list(predict(args.video, load_model()))
        if not rows:
            parser.error("No frames decoded")
        print(json.dumps(rows, indent=2, allow_nan=False))
    except (ValueError, RuntimeError, OSError, IndexError, av.error.FFmpegError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
