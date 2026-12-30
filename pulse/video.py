from pathlib import Path
import av
import cv2
import numpy as np

cv2.setNumThreads(1)
WINDOW = 20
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
            if prev is not None and cv2.absdiff(tiny, prev).mean() > 26:
                flags.add("cut")
                box = None
                detect_at = t
            prev = tiny
            if t >= detect_at:
                detect_at = t + .24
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
                        if np.max(abs(new - box)) > box[2] * .35:
                            flags.add("motion")
                        new = .88 * box + .12 * new
                    box = new
                if min(h, w) < 120 or blockiness(gray) > 6:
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
        if sample[0] >= start + WINDOW:
            yield start, start + WINDOW, batch
            start = int(sample[0] // WINDOW) * WINDOW
            batch = []
        batch.append(sample)
    if batch:
        yield start, min(start + WINDOW, batch[-1][0] + 1/30), batch
