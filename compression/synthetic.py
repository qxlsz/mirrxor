"""Deterministic synthetic inputs for compression gate tests. No recordings."""
import subprocess

import numpy as np

T = np.arange(600) / 30
BASE = np.array([160., 120., 90.])
SIZE = (640, 480)
FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
X264 = ["-threads", "1", "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p"]


def batch(colors):
    """600 samples of 3 regions x RGB in the shape mirror.analyze expects."""
    return [(float(t), c, set()) for t, c in zip(T, colors)]


def flat():
    return np.tile(BASE, (600, 3, 1))


def tone(bpm, amplitude=1.):
    """Green-channel sinusoid shared by all regions."""
    colors = flat()
    colors[:, :, 1] += amplitude * np.sin(2*np.pi*bpm/60*T)[:, None]
    return colors


def white(rng, sd=.1):
    return rng.normal(0, sd, (600, 3, 3))


def smooth(rng, rho, sd=.1):
    """AR(1) noise, a stand-in for temporally smoothed residue."""
    e = rng.normal(0, sd, (600, 3, 3))
    x = np.zeros_like(e)
    for i in range(1, 600):
        x[i] = rho*x[i-1] + e[i]
    return x


def grid(step, period=8, offset=0, n=128):
    """Vertical stripes of the given grey step with edges every period pixels."""
    row = (np.arange(n) + offset)//period % 2*step + 100
    return np.tile(row, (n, 1)).astype(np.uint8)


def scene(frames=90, seed=7):
    """Drifting gradients with seeded sensor noise, RGB uint8."""
    w, h = SIZE
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    out = np.empty((frames, h, w, 3), np.uint8)
    for i in range(frames):
        base = 110 + 40*np.sin((x + 2*i)/53.) + 30*np.cos((y - i)/37.)
        image = np.stack([base + 20, base, base - 25], -1) + rng.normal(0, 4, (h, w, 3))
        out[i] = np.clip(image, 0, 255)
    return out


def encode(raw, path, *args, rate=30, inputs=()):
    subprocess.run([*FFMPEG, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % SIZE,
                    "-r", str(rate), "-i", "-", *inputs, *args, str(path)],
                   input=raw.tobytes(), check=True)


def transcode(src, path, *args):
    subprocess.run([*FFMPEG, "-i", str(src), *args, str(path)], check=True)
