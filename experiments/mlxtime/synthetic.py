"""Drawn faces, capture timing and delivery faults. No camera, photographs or participant data."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import cv2
import numpy as np

WIDTH, HEIGHT = 320, 240  # Haar runs at full scale up to 360 pixels.
PULSE = np.float32([.08, .55, .12])  # BGR levels, as in macpulse/verify.py.
ONSET = 22.  # Seconds of good video before a fault.


def draw(size, skin):
    """Ellipses that OpenCV's own frontal cascade accepts. Returns BGR patch and mask."""
    n, skin = 4 * size, np.float32(skin[::-1])
    face, mask = np.full((n, n, 3), skin, np.float32), np.zeros((n, n), np.float32)

    def oval(image, x, y, a, b, color):
        cv2.ellipse(image, (int(x*n), int(y*n)), (int(a*n), int(b*n)), 0, 0, 360, color, -1, cv2.LINE_AA)

    oval(mask, .5, .5, .42, .56, 1.)
    for side in (.3, .7):
        for y, a, b, shade in ((.4, .13, .075, .55), (.4, .085, .035, 1.25),
                               (.4, .035, .035, .15), (.31, .13, .02, .3)):
            oval(face, side, y, a, b, (skin*shade).tolist())
    oval(face, .5, .52, .05, .14, (skin*1.12).tolist())
    for x in (.46, .54):
        oval(face, x, .64, .02, .012, (skin*.4).tolist())
    oval(face, .5, .78, .14, .035, (skin*np.float32([.7, .55, .85])).tolist())
    face = cv2.GaussianBlur(face, (0, 0), n*.008)
    return tuple(cv2.resize(v, (size, size), interpolation=cv2.INTER_AREA) for v in (face, mask))


class Scene:
    """One drawn face at a time with a sinusoidal pulse, region noise and pixel noise."""

    def __init__(self, seed, gain=1., region_noise=.25):
        self.rng = np.random.default_rng(seed)
        self.gain, self.region_noise = gain, region_noise
        self.grain = self.rng.normal(0, 2, (HEIGHT+97, WIDTH+101, 3)).astype(np.float32)
        ramp = np.linspace(110, 150, WIDTH)[None, :, None] * [.95, 1, 1.02]
        self.wall = np.broadcast_to(ramp, (HEIGHT, WIDTH, 3)).astype(np.float32)
        self.patches = {}

    def person(self, bpm, x, skin=None):
        rng = self.rng
        skin = np.float32([190, 145, 118]) + np.float32(rng.uniform(-15, 15)) if skin is None else skin
        return dict(skin=tuple(map(float, skin)), size=int(rng.integers(118, 138)), bpm=bpm,
                    at=(x + int(rng.integers(0, 25)), int(rng.integers(40, 65))),
                    phase=rng.uniform(0, 2*np.pi))

    def frame(self, t, who):
        image = self.wall.copy()
        if who:
            key, s, (x, y) = (who["skin"], who["size"]), who["size"], who["at"]
            if key not in self.patches:
                self.patches[key] = draw(s, who["skin"])
            face, mask = self.patches[key]
            wave = np.float32(np.sin(2*np.pi*who["bpm"]/60*t + who["phase"]) * self.gain)
            face = face + wave*PULSE
            noise = np.float32(self.rng.normal(0, self.region_noise, (3, 3)))
            half = s // 2
            for area, value in zip((np.s_[:half], np.s_[half:, :half], np.s_[half:, half:]), noise):
                face[area] += value
            view = image[y:y+s, x:x+s]
            view += (face - view) * mask[..., None]
        i, j = self.rng.integers(0, 97), self.rng.integers(0, 101)
        image += self.grain[i:i+HEIGHT, j:j+WIDTH]
        return np.clip(image, 0, 255).astype(np.uint8)


def through(frames, *codec, layout="bgr24"):
    """Encode and decode frames with a real ffmpeg encoder."""
    h, w = frames[0].shape[:2]
    run = ["ffmpeg", "-nostdin", "-v", "error"]
    raw = ["-f", "rawvideo", "-pix_fmt", layout]
    with TemporaryDirectory() as folder:
        path = str(Path(folder) / "clip.mp4")
        subprocess.run(run + raw + ["-s", f"{w}x{h}", "-r", "30", "-i", "pipe:0", *codec, "-pix_fmt", "yuv420p", path],
                       input=b"".join(f.tobytes() for f in frames), check=True)
        data = subprocess.run(run + ["-i", path] + raw + ["pipe:1"], stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(data, np.uint8).reshape(-1, h, w, 3)


def frozen_oval():
    """The single 160x120 BGR image behind the 42 BPM finding in commit 66bd73d."""
    y, x = np.mgrid[:120, :160].astype(float)
    wave = 14*np.sin(x*.13 + y*.07) + 9*np.cos(x*.09 - y*.11)
    image = np.rint(np.stack([64+wave, 74+wave*.9, 92+wave*1.1], 2)).clip(0, 255)
    v, u = np.mgrid[:86, :82].astype(float)
    a, b = (u-40.5)/41, (v-42.5)/43
    radius = np.hypot(a, b)
    alpha = np.where(radius <= .92, 1, np.clip((1.05-radius)/.13, 0, 1))[..., None]
    shade = -22*(a*a*.65 + b*b*.55) + 5*np.sin(u*.19)*np.cos(v*.17)
    view = image[15:101, 37:119]
    view[:] = np.rint(alpha*(shade[..., None] + [186, 146, 122]) + (1-alpha)*view).clip(0, 255)
    return image[..., ::-1].astype(np.uint8)


OVAL_BOX = 37, 15, 82, 86  # The oval has no features for Haar, so tests supply this box.


def timing(name, rng, seconds):
    """Capture times in seconds. Each frame is drawn at the time it was captured."""
    t = np.arange(round(seconds*30)) / 30
    if name == "vfr":
        # Low-light style switching between 30 and 15 fps every 5 seconds.
        return t[(t % 10 < 5) | (np.arange(len(t)) % 2 == 0)]
    if name == "drop":
        return t[np.r_[True, rng.random(len(t)-1) > .3]]
    if name == "burst":
        return t[(t + rng.uniform(0, 2)) % 2 < 1.5]
    if name == "jitter":
        return t + np.r_[0, rng.uniform(-.012, .012, len(t)-1)]
    return t
