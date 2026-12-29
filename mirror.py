"""Mirror v0.1. Offline pulse research prototype."""
import argparse
import csv
import json
from pathlib import Path
import sys

import av
import cv2
import numpy as np

cv2.setNumThreads(1)
WINDOW = 20
BPM = np.arange(42, 181)
WEIGHTS = Path(__file__).with_name("weights.json")
REGIONS = [(0.28, .13, .72, .30), (.15, .55, .41, .72), (.59, .55, .85, .72)]


def blockiness(gray):
    # Excess discontinuity at 8-pixel codec boundaries.
    def excess(a):
        d = np.abs(np.diff(a.astype(np.float32), axis=1))
        return d[:, 7::8].mean() - d.mean()
    return max(excess(gray), excess(gray.T))


def frames(path, rate_override=None):
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    box = prev = origin = last = None
    detect_at = 0
    with av.open(str(Path(path).resolve()), options={"protocol_whitelist": "file"}) as video:
        stream = video.streams.video[0]
        bitrate = stream.bit_rate
        fps = stream.average_rate
        for index, frame in enumerate(video.decode(video=0)):
            if frame.time is None or (last is not None and frame.time <= last):
                raise ValueError("Missing or unordered timestamps")
            last = frame.time
            if origin is None:
                origin = last
            t = index / rate_override if rate_override else last - origin
            rgb = frame.to_ndarray(format="rgb24")
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            h, w = gray.shape
            tiny = cv2.resize(gray, (64, 48), interpolation=cv2.INTER_AREA)
            flags = set()
            if bitrate and fps and 0 < bitrate / float(fps) / w / h < .005:
                flags.add("compression")
            if prev is not None and cv2.absdiff(tiny, prev).mean() > 26:
                flags.add("cut")
                box = None
                detect_at = t
            prev = tiny
            if t >= detect_at:
                detect_at = t + .12
                scale = min(1., 360 / max(w, h))
                small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                faces = detector.detectMultiScale(small, 1.15, 5, minSize=(30, 30))
                if len(faces) != 1:
                    if len(faces) > 1:
                        flags.add("multiple_faces")
                    box = None
                else:
                    new = faces[0].astype(float) / scale
                    if box is not None:
                        if np.max(abs(new - box)) > box[2] * .19:
                            flags.add("motion")
                        new = .75 * box + .25 * new
                    box = new
                if min(h, w) < 120 or blockiness(gray) > 3:
                    flags.add("compression_or_low_resolution")
            colors = None
            if box is not None:
                x, y, a, b = box
                if a < 64:
                    flags.add("compression_or_low_resolution")
                colors = np.array([cv2.mean(rgb[int(y+j*b):int(y+l*b), int(x+i*a):int(x+k*a)])[:3]
                                   for i, j, k, l in REGIONS])
            yield t, colors, flags


def windows(path, rate_override=None):
    start, batch = 0, []
    for sample in frames(path, rate_override):
        while sample[0] >= start + WINDOW:
            yield start, start + WINDOW, batch
            start += WINDOW
            batch = []
        batch.append(sample)
    if batch:
        yield start, min(start + WINDOW, batch[-1][0] + 1/30), batch


def pos(rgb):
    # 1.6 s temporal normalization and overlap-add at 30 Hz.
    chunks = np.lib.stride_tricks.sliding_window_view(rgb, 48, axis=0)
    r, g, b = (chunks / np.maximum(chunks.mean(axis=2, keepdims=True), 1)).transpose(1, 0, 2)
    s, d = g - b, g + b - 2*r
    pulse = s + (s.std(1) / np.maximum(d.std(1), 1e-9))[:, None] * d
    pulse -= pulse.mean(1, keepdims=True)
    out = np.zeros(len(rgb))
    for i in range(48):
        out[i:i+len(pulse)] += pulse[:, i]
    return out / 48


def power(x):
    x = (x - x.mean()) * np.hanning(len(x))
    return abs(np.fft.rfft(x, n=1800)[42:181])**2


def features(colors):
    rgb = colors.mean(1)
    trace = pos(rgb)
    signals = [trace, rgb[:, 1], rgb[:, 1] - rgb[:, 0], *(pos(c) for c in colors.transpose(1, 0, 2))]
    spectra = np.stack([power(x) for x in signals], axis=1)
    return spectra / np.maximum(spectra.sum(0), 1e-14), trace.std()


def analyze(start, end, batch):
    flags = set().union(*(s[2] for s in batch))
    valid = [(t, c) for t, c, _ in batch if c is not None]
    if end - start < WINDOW - .1:
        flags.add("too_short")
    if not valid or len(valid) < .9 * len(batch):
        flags.add("insufficient_face")
    if len(batch) < 15 * (end-start):
        flags.add("low_frame_rate")
    if valid:
        times, colors = zip(*valid)
        if np.diff([start, *times, end]).max() > .21:
            flags.add("gap")
        if len(valid) > 1 and np.percentile(abs(np.diff(np.array(colors).mean(1), axis=0)), 95) > 5:
            flags.add("motion")
    if flags:
        return None, 0., sorted(flags)
    grid = start + np.arange(30*WINDOW)/30
    data = np.stack([np.interp(grid, times, v) for v in np.array(colors).reshape(len(valid), 9).T], 1)
    X, amplitude = features(data.reshape(-1, 3, 3))
    quality = float(np.convolve(X[:, 0], np.ones(7), "valid").max())
    if amplitude < .0001 or quality < .18:
        return None, quality, ["insufficient_signal"]
    return X, quality, []


def predict(window, weights):
    start, end, batch = window
    X, quality, reasons = analyze(start, end, batch)
    return dict(start_s=start, end_s=round(end, 3),
                bpm=None if reasons else int(BPM[np.argmax(X @ weights)]),
                pos_bpm=None if reasons else int(BPM[np.argmax(X[:, 0])]),
                quality=round(quality, 4), reasons="|".join(reasons))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--consent", action="store_true", required=True,
                        help="Confirm consent for pulse analysis and authorization to use this file")
    parser.add_argument("--format", choices=["csv", "json"], default="json")
    parser.add_argument("--weights", type=Path, default=WEIGHTS)
    args = parser.parse_args()
    if not args.video.is_file() or args.video.suffix.lower() not in {".avi", ".mp4", ".webm", ".mov"}:
        parser.error("Provide a local MP4, WebM, MOV or AVI file")
    try:
        weights = np.array(json.loads(args.weights.read_text())["coefficients"], float)
        rows = [predict(win, weights) for win in windows(args.video)]
    except (ValueError, OSError, av.error.FFmpegError, IndexError, KeyError) as error:
        parser.error(str(error))
    if not rows:
        parser.error("No frames decoded")
    if args.format == "json":
        print(json.dumps(rows, indent=2))
    else:
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
