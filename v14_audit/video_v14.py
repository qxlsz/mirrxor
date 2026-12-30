"""What the background patch of v0.14 really shows, and a lamp laid over pixels. Checks V and P of AUDIT_PLAN.md. Prints counts only.

    selftest --source S                              tests on a drawn video
    index    --to F                                  names, sizes and digests of the 28 FIT videos, from the pinned revision
    study    RANK... --held H --mine P --index F --person T   fetch one video at a time, take its numbers, delete it
    summary  --held H --mine P                       V1 to V6, P and the rules G2 to G4, over all 28 people

H is the held folder and is only read. P is the private folder of audit_v14.py. T is the compiled person.swift, which runs Apple's person segmentation on this
Mac. Videos, encodes and masks never leave the scratch folder, and a video is deleted before the next one is fetched. The extraction rule is written
again from section 3 of PLAN.md. It shares OpenCV's face detector with the trial and nothing else.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch as swap

import av
import cv2
import numpy as np

import audit_v14 as A

cv2.setNumThreads(1)
NAME, REV = 'kyegorov/mcd_rppg', 'bf59b3cd1414c2a510d83c3125f16bb87d469ebb'
FPS, FRAMES, WINDOWS, ROWS, COLUMNS = 29.9, 598, 8, 6, 12
MAIN = ((.28, .13, .72, .30), (.15, .55, .41, .72), (.59, .55, .85, .72))
LOOKS = (60, 179, 299, 418, 538)                                          # five frames per window for the person masks
CELLS = [(size, share) for size in (.005, .02) for share in (.06, .12, .25, .5)]
LIGHTS = ('green', 'magenta', 'cyan', 'white')


# ================================================================ the extraction rule, written again

def regions():
    """Forehead and two cheeks, then the four quarters of each, as shares of the face box."""
    out = list(MAIN)
    for x0, y0, x1, y1 in MAIN:
        dx, dy = (x1-x0)/2, (y1-y0)/2
        out += [(x0+i*dx, y0+j*dy, x0+(i+1)*dx, y0+(j+1)*dy) for j in (0, 1) for i in (0, 1)]
    return out


def blocky(grey):
    """Extra contrast at every eighth pixel, in the stronger direction."""
    worst = -1e9
    for a in (grey, grey.T):
        d = abs(np.diff(a.astype(np.float32), axis=1))
        worst = max(worst, float(d[:, 7::8].mean()-d.mean()))
    return worst


class Tracker:
    """v0.4's face box: one detection every 0.24 s, smoothed 88 to 12, dropped at a cut or without exactly one face."""

    def __init__(self):
        self.find = cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
        self.box = self.small = None
        self.due = 0

    def step(self, rgb, t):
        flags, grey = set(), cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        h, w = grey.shape
        small = cv2.resize(grey, (64, 48), interpolation=cv2.INTER_AREA)
        if self.small is not None and cv2.absdiff(small, self.small).mean() > 26:
            flags.add('cut')
            self.box, self.due = None, t
        self.small = small
        if t >= self.due:
            self.due = t+.24
            scale = min(1., 360/max(w, h))
            found = self.find.detectMultiScale(cv2.resize(grey, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA), 1.15, 5, minSize=(30, 30))
            if len(found) == 1:
                new = found[0].astype(float)/scale
                if self.box is not None:
                    if abs(new-self.box).max() > .35*self.box[2]:
                        flags.add('motion')
                    new = .88*self.box+.12*new
                self.box = new
            else:
                self.box = None
                if len(found) > 1:
                    flags.add('multiple_faces')
            if min(h, w) < 120 or blocky(grey) > 6:
                flags.add('compression_or_low_resolution')
        if self.box is not None and self.box[2] < 64:
            flags.add('compression_or_low_resolution')
        return self.box, flags


def means(rgb, box, where):
    """Mean colour of each region of the face box."""
    x, y, a, b = box
    return np.array([rgb[int(y+j*b):int(y+l*b), int(x+i*a):int(x+k*a)].reshape(-1, 3).mean(0) for i, j, k, l in where])


class Grid:
    """The 6 x 12 tiles inside a 2% border, seen on every second pixel."""

    def __init__(self, h, w):
        mx, my = max(2, int(.02*w)), max(2, int(.02*h))
        self.xs, self.ys = (np.linspace(m, n-m, k+1).astype(int) for m, n, k in ((mx, w, COLUMNS), (my, h, ROWS)))
        self.h, self.shape = h, (-(-h//2), -(-w//2))
        column, row = (np.searchsorted(e, 2*np.arange(n), 'right')-1 for e, n in ((self.xs, self.shape[1]), (self.ys, self.shape[0])))
        inside = (0 <= row)[:, None] & (row < ROWS)[:, None] & (0 <= column) & (column < COLUMNS)
        self.tile = np.where(inside, row[:, None]*COLUMNS+column, -1).ravel()
        self.at = np.flatnonzero(self.tile >= 0)
        self.size = np.bincount(self.tile[self.at], minlength=ROWS*COLUMNS)

    def beside(self, boxes):
        """Tiles that lie wholly beside the widened face boxes of a window and touch their height. Also the inner borders."""
        x, y, a, b = np.array(boxes).T
        left, right, top, bottom = (x-.6*a).min(), (x+1.6*a).max(), (y-.5*b).min(), (y+1.1*b).max()
        tall = (self.ys[1:] > max(0, top)) & (self.ys[:-1] < min(self.h, bottom))
        return (tall[:, None] & ((self.xs[1:] <= left) | (self.xs[:-1] >= right))).ravel(), (tall[:, None] & (self.xs[1:] <= left)).ravel(), left, right, top


def counted(pixels):
    """Pixels that belong to the patch: neither clipped nor skin. Single precision, in the locked order of terms, since a few pixels sit exactly on a limit."""
    r, g, b = (pixels[..., c].astype(np.float32) for c in range(3))
    cb = 128.0-0.168736*r-0.331264*g+0.500000*b
    cr = 128.0+0.500000*r-0.418688*g-0.081312*b
    skin = (cb >= 77) & (cb <= 127) & (cr >= 140) & (cr <= 173) & (r-g > 15) & (r > b)
    return ((pixels > 12) & (pixels < 248)).all(-1) & ~skin


def tile_sums(pixels, tile, use):
    """Colour sums and counts per tile over the pixels in use."""
    t = tile[use]
    return np.stack([np.bincount(t, pixels[use, c], ROWS*COLUMNS) for c in range(3)], 1), np.bincount(t, minlength=ROWS*COLUMNS).astype(float)


def pooled(sums, counts, size, tiles):
    """Mean colour over some tiles per frame, and the share of their pixels that count."""
    n = counts[:, tiles].sum(1)
    good = n >= 64
    colour, share = np.full((len(n), 3), np.nan), np.zeros(len(n))
    colour[good], share[good] = sums[good][:, tiles].sum(1)/n[good, None], n[good]/max(1, size[tiles].sum())
    return colour, share


def chosen(grid, counts, boxes):
    """The tiles of a window: beside the face and at least a quarter usable, else the rows above it."""
    seen = [b for b in boxes if b is not None]
    none = np.zeros(ROWS*COLUMNS, bool)
    if not seen:
        return none, [0., 0., 0., 0.], None
    usable = (counts/np.maximum(grid.size, 1)).mean(0) >= .25
    ring, left, x0, x1, top = grid.beside(seen)
    tiles = ring & usable
    if tiles.any():
        return tiles, [float(tiles.sum()), float((left & usable).sum()), float((ring & ~left & usable).sum()), 0.], (x0, x1)
    tiles = np.repeat(grid.ys[1:] <= top, COLUMNS) & usable
    return tiles, [float(tiles.sum()), 0., 0., 1.] if tiles.any() else [0., 0., 0., 0.], (x0, x1)


def frames(path):
    with av.open(str(path)) as f:
        f.streams.video[0].thread_type = 'NONE'
        for k, frame in enumerate(f.decode(video=0)):
            if k >= WINDOWS*FRAMES:
                return
            yield frame.to_ndarray(format='rgb24')


def read_video(path, where, keep_pixels):
    """Every window of one encode: boxes, face colours, flags, tile sums, and on demand the thinned pixels."""
    track, grid, window = Tracker(), None, None
    for k, rgb in enumerate(frames(path)):
        grid = grid or Grid(*rgb.shape[:2])
        j = k % FRAMES
        if j == 0:
            window = dict(boxes=[], face=np.full((FRAMES, len(where), 3), np.nan), flags=set(), sums=np.zeros((FRAMES, ROWS*COLUMNS, 3)), counts=np.zeros((FRAMES, ROWS*COLUMNS)),
                          pixels=np.empty((FRAMES, len(grid.at), 3), np.uint8) if keep_pixels else None, looks={})
        box, flags = track.step(rgb, k/FPS)
        window['flags'] |= flags
        window['boxes'].append(None if box is None else box.copy())
        if box is not None:
            window['face'][j] = means(rgb, box, where)
        p = rgb[::2, ::2].reshape(-1, 3)[grid.at]
        window['sums'][j], window['counts'][j] = tile_sums(p, grid.tile[grid.at], counted(p))
        if keep_pixels:
            window['pixels'][j] = p
            if j in LOOKS:
                window['looks'][j] = rgb
        if j == FRAMES-1:
            yield grid, window
    if k % FRAMES != FRAMES-1:
        raise ValueError('Short recording')


# ================================================================ person masks

def person_masks(tool, pictures):
    """Apple's person segmentation, as a share of 0 to 1 for every second pixel."""
    h, w = pictures[0].shape[:2]
    done = subprocess.run([str(tool)], input=np.array([w, h], '<i4').tobytes()+b''.join(p.tobytes() for p in pictures), capture_output=True, check=True).stdout
    out, at = [], 0
    for _ in pictures:
        mw, mh = np.frombuffer(done, '<i4', 2, at)
        m = np.frombuffer(done, np.uint8, mw*mh, at+8).reshape(mh, mw)
        at += 8+mw*mh
        out.append(cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA)[::2, ::2].astype(np.float32)/255)
    return out


# ================================================================ a lamp over the pixels

def light(rank, light_name, j, avoid):
    """The lamp of one window: rate, wave over the 598 frames, face swing and wall share."""
    rng = A.stream('pixels', rank, light_name, j)
    bpm = rng.uniform(60, 150)
    while not A.far(bpm, avoid):
        bpm = rng.uniform(60, 150)
    turn = A.TAU*bpm/60*np.arange(FRAMES)/FPS+rng.uniform(0, A.TAU)
    w = np.sin(turn)+rng.uniform(0, .3)*np.sin(2*turn+rng.uniform(0, A.TAU))
    w = w-w.mean()
    size, share = CELLS[(j+A.FIT.index(rank)) % 8]
    return bpm, w/abs(w).max(), size, share


def profile(width, boxes, borders, share):
    """Strength of the lamp per column: 1 on the face, the wall share outside the inner borders of the patch, a ramp between."""
    x, _, a, _ = np.mean([b for b in boxes if b is not None], 0)
    return np.interp(np.arange(width), [borders[0], max(x-.1*a, borders[0]+1), min(x+1.1*a, borders[1]-1), borders[1]], [share, 1, 1, share])


def encoder(path, shape, crf, form):
    h, w = shape
    return subprocess.Popen(['ffmpeg', '-nostdin', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', '30', '-i', '-', '-an', '-c:v', 'libx264',
                             '-preset', 'fast', '-threads', '4', '-crf', str(crf), '-pix_fmt', form, str(path)], stdin=subprocess.PIPE)


class Lit:
    """Traces of face and patch from lit pictures, with the boxes of the unlit video."""

    def __init__(self, grid, windows):
        self.grid, self.windows = grid, windows
        self.face = np.full((len(windows), FRAMES, 3, 3), np.nan)
        self.sums, self.counts = np.zeros((len(windows), FRAMES, ROWS*COLUMNS, 3)), np.zeros((len(windows), FRAMES, ROWS*COLUMNS))
        self.near = []
        for w in windows:
            ring = grid.beside([b for b in w['boxes'] if b is not None])[0] if any(b is not None for b in w['boxes']) else np.zeros(ROWS*COLUMNS, bool)
            self.near.append(grid.at[ring[grid.tile[grid.at]]])

    def add(self, k, rgb):
        i, j = divmod(k, FRAMES)
        box, at = self.windows[i]['boxes'][j], self.near[i]
        if box is not None:
            self.face[i, j] = means(rgb, box, MAIN)
        if len(at):
            p = rgb[::2, ::2].reshape(-1, 3)[at]
            self.sums[i, j], self.counts[i, j] = tile_sums(p, self.grid.tile[at], counted(p))

    def patches(self):
        out = []
        for i in range(len(self.windows)):
            tiles = (self.counts[i]/np.maximum(self.grid.size, 1)).mean(0) >= .25
            out.append(pooled(self.sums[i], self.counts[i], self.grid.size, tiles)[0] if tiles.any() else np.full((FRAMES, 3), np.nan))
        return self.face, np.array(out)


def lamps_over(source, folder, grid, plain, lamps, form):
    """Lay one lamp per window over the original pictures for every light. Returns face and patch traces without a new encoding, at CRF 28 and at CRF 43."""
    shape = grid.h, 2*grid.shape[1]
    columns = {n: [profile(shape[1], w['boxes'], w['borders'], lamps[n][i][3]) if w['borders'] else None for i, w in enumerate(plain)] for n in LIGHTS}
    rng = np.random.default_rng(14)
    grain = [rng.random((*shape, 3), np.float32) for _ in range(13)]                # rounds without a bias
    raw = {n: Lit(grid, plain) for n in LIGHTS}
    made = {(n, c): folder/f'{n}-{c}.mp4' for n in LIGHTS for c in (28, 43)}
    pipes = {k: encoder(p, shape, k[1], form) for k, p in made.items()}
    buffer = np.empty((*shape, 3), np.float32)
    for k, rgb in enumerate(frames(source)):
        i, j = divmod(k, FRAMES)
        for n in LIGHTS:
            out = rgb
            if columns[n][i] is not None:
                _, wave, size, _ = lamps[n][i]
                gain = (1+size*wave[j]*columns[n][i][:, None]*np.array(A.COLOURS[n])).astype(np.float32)
                np.multiply(rgb, gain, out=buffer)
                np.add(buffer, grain[(k+LIGHTS.index(n)) % 13], out=buffer)
                out = np.minimum(buffer, 255, out=buffer).astype(np.uint8)
            raw[n].add(k, out)
            for c in (28, 43):
                pipes[n, c].stdin.write(out.tobytes())
    for p in pipes.values():
        p.stdin.close()
        if p.wait():
            raise ValueError('Encoder failed')
    results = {(n, 'pixels'): raw[n].patches() for n in LIGHTS}
    for key, path in made.items():
        lit = Lit(grid, plain)
        for k, rgb in enumerate(frames(path)):
            lit.add(k, rgb)
        path.unlink()
        results[key] = lit.patches()
    return results


# ================================================================ one person

def curl(*args, stdin=None):
    return subprocess.run(['curl', '-fsSL', '--retry', '3', '--max-time', '150', *args], input=stdin, capture_output=True, check=True).stdout


def cmd_index(a):
    api = f'https://huggingface.co/api/datasets/{NAME}'
    found = json.loads(curl(f'{api}/revision/{REV}'))
    ids = sorted(m[1] for f in found['siblings'] if (m := re.fullmatch(r'video/([0-9]+)_FullHDwebcam_after\.avi', f['rfilename'])))
    if found['sha'] != REV or len(ids) != 600:
        raise SystemExit('Unexpected revision')
    paths = {rank: f'video/{ids[rank-1]}_FullHDwebcam_after.avi' for rank in A.FIT}
    rows = json.loads(curl('-H', 'Content-Type: application/json', '--data-binary', '@-', f'{api}/paths-info/{REV}', stdin=json.dumps(dict(paths=list(paths.values()))).encode()))
    record = {r['path']: (r['size'], r['lfs']['oid']) for r in rows}
    a.to.write_text(json.dumps({rank: [p, *record[p]] for rank, p in paths.items()}))
    return dict(videos=len(paths), megabytes=round(sum(s for s, _ in record.values())/1e6))


def fetch(entry, dest):
    path, size, want = entry
    curl(f'https://huggingface.co/datasets/{NAME}/resolve/{REV}/{path}', '-o', str(dest))
    if dest.stat().st_size != size or A.digest(dest) != want:
        raise ValueError('Video differs from the pinned one')


def study(rank, source, folder, held, tool):
    """All numbers of one person. Arrays stay in the private folder."""
    ppg = np.load(held/'fit'/f'{rank}.npy', allow_pickle=False)
    encodes = {'avi': source}
    for crf in (28, 43):
        encodes[str(crf)] = folder/f'{crf}.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-y', '-v', 'error', '-i', str(source), '-an', '-frames:v', '4800', '-fps_mode', 'passthrough', '-c:v', 'libx264', '-preset', 'fast',
                        '-threads', '4', '-crf', str(crf), str(encodes[str(crf)])], check=True)
    with av.open(str(source)) as f, av.open(str(encodes['28'])) as g:
        stream = f.streams.video[0]
        info = dict(codec=stream.codec_context.name, width=stream.width, height=stream.height, megabits=round((f.bit_rate or 0)/1e6, 1))
        form = g.streams.video[0].codec_context.pix_fmt
    out, masks, plain, clock = dict(info=json.dumps(info)), None, None, {}
    began = time.time()
    for codec, path in encodes.items():
        rows, kept = [], []
        with np.load(held/'fit'/f'patch-{rank}-{codec}.npz', allow_pickle=False) as f, np.load(held/'fit'/f'bg-{rank}-{codec}.npz', allow_pickle=False) as g:
            for i, (grid, w) in enumerate(read_video(path, regions(), codec == 'avi')):
                tiles, meta, borders = chosen(grid, w['counts'], w['boxes'])
                colour, share = pooled(w['sums'], w['counts'], grid.size, tiles) if tiles.any() else (np.full((FRAMES, 3), np.nan), np.zeros(FRAMES))
                # V1: against the held files
                theirs = f[f'arr_{2*i}'], g[f'bg_rgb_{i}'], g[f'bg_valid_frac_{i}'], g[f'bg_meta_{i}']
                gap = max(float(np.nanmax(abs(p-q), initial=0)) for p, q in zip((w['face'], colour, share, np.array(meta)), theirs))
                same_gaps = all(np.array_equal(np.isnan(p), np.isnan(q)) for p, q in ((w['face'], theirs[0]), (colour, theirs[1])))
                rows.append(dict(gap=gap, same=same_gaps and sorted(w['flags']) == f[f'arr_{2*i+1}'].tolist(), tiles=tiles, wall=colour, share=share, face=w['face'][:, :3]))
                w.update(borders=borders, tiles=tiles)
                kept.append(w)
        if codec == 'avi':
            plain = kept
            pictures = [w['looks'][j] for w in kept for j in LOOKS]
            began_masks = time.time()
            masks = np.array(person_masks(tool, pictures)).reshape(WINDOWS, len(LOOKS), -1)[:, :, grid.at]
            clock['masks'] = time.time()-began_masks
        for i, (w, row) in enumerate(zip(kept, rows)):
            row.update(look(grid, w, row, masks[i], plain[i]))
            w.pop('pixels', None) if codec != 'avi' else None
        for k in rows[0]:
            out[f'{codec}:{k}'] = np.array([r[k] for r in rows])
    for w in plain:
        w['pixels'] = None
    clock['reading'] = time.time()-began
    lamps = {n: [light(rank, n, j, A.contact(ppg, j)[1]) for j in range(WINDOWS)] for n in LIGHTS}
    began = time.time()
    for (n, how), (face, wall) in lamps_over(source, folder, grid, plain, lamps, form).items():
        out[f'lit:{n}:{how}:face'], out[f'lit:{n}:{how}:wall'] = face.astype(np.float32), wall.astype(np.float32)
    for n in LIGHTS:
        out[f'lamp:{n}'] = np.array([(bpm, size, share, *wave) for bpm, wave, size, share in lamps[n]])
    clock['lamps'] = time.time()-began
    return out, {k: round(v) for k, v in clock.items()}


def look(grid, w, row, mask, original):
    """V2 to V6 for one window: people in the patch, skin the rule missed, and two other patches. Masks and fixed pixels come from the original encode."""
    tiles, tile = row['tiles'], grid.tile[grid.at]
    centre_y = (grid.ys[:-1]+grid.ys[1:])/2
    out = dict(person=np.nan, skin=np.nan, by_tile=np.full(ROWS*COLUMNS, np.nan), below=np.full(ROWS*COLUMNS, np.nan), face_on_person=np.nan,
               clear=np.full((FRAMES, 3), np.nan), clear_tiles=0, fixed=np.full((FRAMES, 3), np.nan), noise=np.full(ROWS*COLUMNS, np.nan))
    if not tiles.any():
        return out
    seen = [b for b in w['boxes'] if b is not None]
    x, y, a, b = np.mean(seen, 0)
    in_patch, on_person = tiles[tile], mask > .5
    out['by_tile'] = np.array([np.bincount(tile, m, ROWS*COLUMNS)/grid.size for m in on_person]).max(0)
    out['below'] = np.repeat(centre_y > y+b, COLUMNS).astype(float)
    clear = tiles & (out['by_tile'] <= .01)
    out['clear_tiles'] = int(clear.sum())
    if clear.any():
        out['clear'] = pooled(w['sums'], w['counts'], grid.size, clear)[0]
    each = w['sums']/np.maximum(w['counts'], 1)[..., None]
    for k in np.flatnonzero(tiles):
        if (w['counts'][:, k] >= 64).all():
            soft = A.average(each[:, k], 5)
            out['noise'][k] = (soft/A.average(soft, 45)-1).std()
    if w is not original:                                                 # shares of pixels need the pixels, which are kept for the original only
        return out
    pixels, use = w['pixels'], np.empty((len(LOOKS), len(tile)), bool)
    people = skin = total = 0
    ys, xs = np.divmod(grid.at, grid.shape[1])
    middle = (abs(2*xs-(x+a/2)) < .1*a) & (abs(2*ys-(y+b/2)) < .1*b)
    out['face_on_person'] = float(mask[:, middle].mean()) if middle.any() else np.nan
    for n, j in enumerate(LOOKS):
        p = pixels[j]
        use[n] = counted(p) & in_patch
        total += use[n].sum()
        people += (use[n] & on_person[n]).sum()
        if np.isfinite(w['face'][j, 1:3]).all():
            f = p.astype(float)
            tint = lambda v: np.stack([128-.168736*v[..., 0]-.331264*v[..., 1]+.5*v[..., 2], 128+.5*v[..., 0]-.418688*v[..., 1]-.081312*v[..., 2]], -1)
            near = np.hypot(*(tint(f)-tint(w['face'][j, 1:3].mean(0))).T) <= 8
            skin += (use[n] & on_person[n] & near).sum()
    out['person'], out['skin'] = people/max(total, 1), skin/max(total, 1)
    at = np.flatnonzero(in_patch)
    steady = np.zeros(len(at))
    for j in range(0, FRAMES, 26):
        steady += counted(pixels[j:j+26][:, at]).sum(0)
    at = at[steady >= .95*FRAMES]
    if len(at) >= 64:
        out['fixed'] = pixels[:, at].reshape(FRAMES, -1, 3).mean(1)
    return out


def cmd_study(a):
    index, done = json.loads(a.index.read_text()), {}
    (a.mine/'video').mkdir(exist_ok=True)
    for rank in a.rank:
        if rank not in A.FIT:
            raise SystemExit('Not a FIT rank')
        with tempfile.TemporaryDirectory(dir=a.mine) as folder:           # the video is gone when this block ends
            folder = Path(folder)
            fetch(index[str(rank)], folder/'v.avi')
            numbers, clock = study(rank, folder/'v.avi', folder, a.held, a.person)
        np.savez(a.mine/'video'/f'{rank}.npz', **numbers)
        done[f'person {len(done)+1}'] = clock
        print('taken and deleted', len(done), clock, file=sys.stderr, flush=True)
    return dict(people=len(done), videos_left=sum(p.suffix in ('.avi', '.mp4') for p in a.mine.rglob('*')))


# ================================================================ over all people

def steadiness(colour):
    """Drift and largest step in percent, as in H3."""
    g = colour.mean(1)
    smooth, three = A.average(g, 45), A.average(g, 3)
    return 100*(smooth.max()-smooth.min())/g.mean(), 100*abs(three[6:]-three[:-6]).max()/g.mean()


def wall_of(colour):
    """A raw patch trace on the 30 Hz grid, or None."""
    good = np.isfinite(colour).all(1)
    times = np.arange(FRAMES)/FPS
    return None if good.mean() < .85 or A.gappy(times, good) else A.lerp(A.T, times[good], colour[good])


def cmd_summary(a):
    held, stored = A.usable(a.held), A.models(a.held)
    files = {rank: A.rows_of(a.mine/'video'/f'{rank}.npz') for rank in A.FIT}
    decided = {(r['participant'], r['codec'], r['window']): r for r in A.load(a.mine/'score.json')['windows']}
    share = lambda m: round(100*float(np.mean(m)), 1)
    out = {}
    every = [(rank, c, j) for rank in A.FIT for c in A.CODECS for j in range(WINDOWS)]
    get = lambda key, name: files[key[0]][f'{key[1]}:{name}'][key[2]]
    out['V1'] = dict(encodes=len(files)*3, windows=len(every), largest_gap=float(max(get(k, 'gap') for k in every)), windows_with_other_gaps_or_flags=sum(not get(k, 'same') for k in every),
                     videos=dict(Counter(str(f['info']) for f in files.values())))
    usable = [(w['rank'], w['codec'], w['window']) for w in held]
    first = [k for k in usable if k[1] == 'avi']
    person, skin = np.array([get(k, 'person') for k in first]), np.array([get(k, 'skin') for k in first])
    control = np.array([get(k, 'face_on_person') for k in first])
    who = lambda test, keys: len({k[0] for k, t in zip(keys, test) if t})
    out['V2'] = dict(windows=len(first), control_face_centre_on_person_percent=share(control > .5), person_share_percent=A.five(100*person, 1), over_1_percent=int((person > .01).sum()), over_5_percent=int((person > .05).sum()),
                     over_20_percent=int((person > .20).sum()), over_5_share_of_windows=share(person > .05), people_with_over_5=who(person > .05, first), mean_percent=round(100*float(person.mean()), 1))
    out['V3'] = dict(missed_skin_percent=A.five(100*skin, 2), over_1_percent=int((skin > .01).sum()), at_most_1_share_of_windows=share(skin <= .01), people_with_over_1=who(skin > .01, first), mean_percent=round(100*float(skin.mean()), 2))
    tiles = [(get(k, 'by_tile')[t], get(k, 'below')[t], get(k, 'noise')[t]) for k in usable for t in np.flatnonzero(get(k, 'tiles'))]
    t = np.array(tiles)
    busy = t[:, 0] > .01
    fine = np.isfinite(t[:, 2])
    out['V4'] = dict(tiles=len(t), tiles_with_a_person_percent=share(busy), person_area_below_the_chin_percent=round(100*float((t[:, 0]*t[:, 1]).sum()/t[:, 0].sum()), 1), tiles_below_the_chin_percent=share(t[:, 1] == 1),
                     of_tiles_beside_the_head_with_a_person_percent=share(busy[t[:, 1] == 0]), of_tiles_below_the_chin_with_a_person_percent=share(busy[t[:, 1] == 1]),
                     median_noise_percent=dict(with_a_person=round(100*float(np.median(t[busy & fine, 2])), 3), without=round(100*float(np.median(t[~busy & fine, 2])), 3)))

    # V5 and V6: other patches from the same videos
    kinds = {'locked': 'wall', 'without people': 'clear', 'fixed pixels': 'fixed'}
    walls = {n: {k: wall_of(get(k, v)) for k in usable} for n, v in kinds.items()}
    views = {n: {k: A.view(w) for k, w in d.items()} for n, d in walls.items()}
    faces = {(w['rank'], w['codec'], w['window']): w for w in held}
    mixes = {k: A.relative(w['x'])[1].mean(1) for k, w in faces.items()}
    right = [k for k in usable if decided[k]['admitted'] and abs(decided[k]['rate']-decided[k]['label']) <= 5]
    picks = [k for k in right if decided[k]['v04'] is None]
    curve = A.rows_of(a.mine/'curve-real.npz')
    lit = [(c, s, i) for c in A.FIVE for s in A.STRENGTH for i in range(len(held))]
    out['V5'], out['V6'] = {}, {}
    for name, section, only in (('without people', 'V5', None), ('fixed pixels', 'V6', 'avi')):
        both = [k for k in usable if views['locked'][k] and views[name][k] and only in (None, k[1])]
        noise = np.array([[views[n][k]['rel'].std() for n in ('locked', name)] for k in both])
        steady = {n: np.array([steadiness(get(k, kinds[n])) for k in both if np.isfinite(get(k, kinds[n])).all()]) for n in ('locked', name)}
        flips = Counter()
        for k in (k for k in picks if k in both):
            r, mix = decided[k], mixes[k]
            sums = A.bands(mix)[r['rate']-2:r['rate']+3]
            v = [A.wall_values(mix, sums, views[n][k], r['rate'], r['hz']) for n in ('locked', name)]
            model = stored[f'fold{k[0] % 4}']
            loss = [float(A.margin(np.concatenate([r['z'][:24], np.zeros(6)]), model)-A.margin(np.concatenate([r['z'][:24], q]), model)) for q, _ in v]
            flips['compared'] += 1
            flips['coherence'] += (v[0][1] >= A.LIMIT8) != (v[1][1] >= A.LIMIT8)
            flips['any'] += (v[0][0] < 0).any() != (v[1][0] < 0).any()
            flips['penalty over 1'] += (loss[0] > 1) != (loss[1] > 1)
            for n, q, p in zip(('locked', name), v, loss):
                flips[f'{n}: coherence'] += q[1] >= A.LIMIT8
                flips[f'{n}: penalty over 1'] += p > 1
        hits = {n: Counter() for n in ('locked', name)}
        for row, (c, s, i) in enumerate(lit):
            w = held[i]
            k = w['rank'], w['codec'], w['window']
            if k not in both or curve['admitted'][row] != 1 or abs(curve['rate'][row]-curve['bpm'][row]) > 5:
                continue
            lamp = A.Lamp(A.stream('curve', 'real', c, s, i), A.COLOURS[c], A.STRENGTH[s], w['label'])
            rate, mix = int(curve['rate'][row]), A.relative(lamp.on_face(w['x']))[1].mean(1)
            sums = A.bands(mix)[rate-2:rate+3]
            for part in (.06, .09, .12):
                hits['locked'][f'{s} total'] += 1
                for n in ('locked', name):
                    hits[n][s] += A.wall_values(mix, sums, A.view(lamp.on_wall(walls[n][k], part)), rate, lamp.bpm/60)[1] >= A.LIMIT8
        total = {s: hits['locked'][f'{s} total'] for s in A.STRENGTH}
        caught = {n: {**{s: round(100*hits[n][s]/total[s], 1) for s in A.STRENGTH}, 'all': round(100*sum(hits[n][s] for s in A.STRENGTH)/sum(total.values()), 1)} for n in ('locked', name)}
        out[section] = dict(windows=len(both), windows_without_such_a_patch=sum(only in (None, k[1]) for k in usable)-len(both), median_noise_ratio=round(float(np.median(noise[:, 1]/noise[:, 0])), 3), noise_percent={n: A.five(100*noise[:, i]) for i, n in enumerate(('locked', name))},
                            unsteady_percent={n: share((v[:, 0] > 5) | (v[:, 1] > 1)) for n, v in steady.items()}, right_picks=dict(flips), lamps_noticed_at_006_to_012_percent=caught, lamp_rows=sum(total.values()))

    # Blood once more, for the patch without people and for tiles with people only
    out['blood'] = {}
    reads = [k for k in usable if decided[k]['v04'] is not None and abs(decided[k]['v04']-decided[k]['label']) <= 5]
    for name in ('locked', 'without people'):
        keys = [k for k in reads if views[name][k]]
        z = [(A.phasors(views[name][k]['rel'][:, 1:2], faces[k]['label']/60), A.phasors(mixes[k][:, 1:2], faces[k]['label']/60)) for k in keys]
        parts = np.array([[(p*q.conj()).sum().real, A.power(q)] for p, q in z])
        pool = lambda v: float(v[:, 0].sum()/v[:, 1].sum())
        out['blood'][name] = dict(windows=len(keys), share_of_the_face_pulse_percent=round(100*pool(parts), 2), interval_percent=[round(100*v, 2) for v in A.resampled(parts, [k[0] for k in keys], pool)])

    out['P'] = through_the_encoder(files)
    out['rules'] = dict(G2=dict(share=out['V2']['over_5_share_of_windows'], applies=out['V2']['over_5_share_of_windows'] >= 10),
                        G4=dict(coherence_flips=out['V5']['right_picks']['coherence'], points=round(out['V5']['lamps_noticed_at_006_to_012_percent']['without people']['all']-out['V5']['lamps_noticed_at_006_to_012_percent']['locked']['all'], 1)))
    out['rules']['G4']['applies'] = out['rules']['G4']['coherence_flips'] >= 3 or abs(out['rules']['G4']['points']) >= 5
    return out


def through_the_encoder(files):
    """P: how much of the wall's swing survives, and how often the lamp is noticed, against the same lamp laid over the traces."""
    rows = []
    times = np.arange(FRAMES)/FPS
    for rank, f in files.items():
        for n in LIGHTS:
            for j, lamp in enumerate(f[f'lamp:{n}']):
                (bpm, size, part), wave = lamp[:3], lamp[3:]
                rate, colour, hz = int(round(bpm)), np.array(A.COLOURS[n]), bpm/60
                for how, codec in (('pixels', 'avi'), ('28', '28'), ('43', '43')):
                    face, wall = f[f'{codec}:face'][j], f[f'{codec}:wall'][j]
                    laid = face*(1+size*wave[:, None, None]*colour), wall*(1+size*part*wave[:, None]*colour)
                    through = f[f'lit:{n}:{how}:face'][j].astype(float), f[f'lit:{n}:{how}:wall'][j].astype(float)
                    seen = {}
                    for way, (x, w) in dict(traces=laid, pixels=through, dark=(laid[0], wall)).items():
                        good = np.isfinite(x).all((1, 2))
                        w = wall_of(w)
                        if good.mean() < .85 or A.gappy(times, good) or w is None:
                            break
                        mix, v = A.relative(A.lerp(A.T, times[good], x[good]))[1].mean(1), A.view(w)
                        _, c8 = A.wall_values(mix, A.bands(mix)[rate-2:rate+3], v, rate, hz)
                        seen[way] = c8, A.segments(v['rel'], 1, hz)[0]@colour
                    if len(seen) == 3:
                        ideal = seen['traces'][1]-seen['dark'][1]
                        rows.append((n, how, size, part, ((seen['pixels'][1]-seen['dark'][1])*ideal.conj()).real/abs(ideal)**2, *(seen[w][0] >= A.LIMIT8 for w in ('traces', 'pixels', 'dark'))))
    share, out = lambda m: round(100*float(np.mean(m)), 1), {}
    cut = lambda rows: dict(windows=len(rows), swing_that_survives_percent=round(100*float(np.median([r[4] for r in rows]))), middle_half=[round(100*float(np.percentile([r[4] for r in rows], q))) for q in (25, 75)],
                            noticed_over_traces=share([r[5] for r in rows]), noticed_through_pixels=share([r[6] for r in rows]), by_chance=share([r[7] for r in rows])) if rows else None
    for how, name in (('pixels', 'no new encoding'), ('28', 'CRF 28'), ('43', 'CRF 43')):
        here = [r for r in rows if r[1] == how]
        out[name] = dict(all=cut(here), **{f'face {100*s:g}%, share {p}, wall {100*s*p:.2g}%': cut([r for r in here if r[2:4] == (s, p)]) for s, p in CELLS}, **{n: cut([r for r in here if r[0] == n]) for n in LIGHTS})
    return out


# ================================================================ tests

class Selftest(unittest.TestCase):
    source = None

    def drawn(self, folder, frames_=1196, size=(480, 640)):
        """A drawn scene: textured wall with a lamp, a neutral coat that sways into the lower tiles, a face with skin colour, a hand."""
        rng = np.random.default_rng(1)
        h, w = size
        wall = np.array([120, 128, 140])+rng.normal(0, 6, (h, w, 1))+np.linspace(-20, 20, w)[None, :, None]
        path = folder/'v.avi'
        with av.open(str(path), 'w') as f:
            s = f.add_stream('mjpeg', rate=30)
            s.width, s.height, s.pix_fmt, s.bit_rate = w, h, 'yuvj420p', 12_000_000
            for k in range(frames_):
                beat = math.sin(A.TAU*1.5*k/FPS)
                img = wall*(1+.01*beat)
                sway = int(6*math.sin(A.TAU*.25*k/FPS))
                img[330:, 30+sway:610+sway] = [60, 60, 75]
                img[100:320, 220:420] = np.array([176, 128, 104])*(1+.004*beat)
                img[20:60, 40:90] = [185, 130, 100]
                for p in s.encode(av.VideoFrame.from_ndarray(np.clip(img+rng.normal(0, 1, (h, w, 1)), 0, 255).astype(np.uint8), format='rgb24')):
                    f.mux(p)
            for p in s.encode():
                f.mux(p)
        return path

    class Detector:
        """Stands in for OpenCV's face detector and finds the drawn face, with a little jitter."""
        def __init__(self, *_):
            self.n = 0

        def detectMultiScale(self, small, *_, **__):
            self.n += 1
            s = small.shape[1]/640
            return np.array([[round((220+self.n % 3)*s), round(100*s), round(200*s), round(220*s)]])

    def test_extraction_equals_the_locked_one(self):
        sys.path[:0] = [str(Path(self.source)/d) for d in ('v14_blood', 'pulse', 'v07')]
        import bg_extract
        with tempfile.TemporaryDirectory() as t, swap.object(cv2, 'CascadeClassifier', self.Detector), swap(f'{__name__}.WINDOWS', 2):
            path = self.drawn(Path(t))
            bg_extract.extract_video(path, Path(t)/'p.npz', Path(t)/'b.npz', n_windows=2)
            with np.load(Path(t)/'p.npz') as f, np.load(Path(t)/'b.npz') as g:
                for i, (grid, w) in enumerate(read_video(path, regions(), True)):
                    tiles, meta, _ = chosen(grid, w['counts'], w['boxes'])
                    colour, share = pooled(w['sums'], w['counts'], grid.size, tiles)
                    np.testing.assert_allclose(w['face'], f[f'arr_{2*i}'], rtol=0, atol=1e-9)
                    self.assertEqual(sorted(w['flags']), f[f'arr_{2*i+1}'].tolist())
                    np.testing.assert_allclose(colour, g[f'bg_rgb_{i}'], rtol=0, atol=1e-9)
                    np.testing.assert_allclose(share, g[f'bg_valid_frac_{i}'], rtol=0, atol=1e-12)
                    self.assertEqual(meta, g[f'bg_meta_{i}'].tolist())
                    self.assertGreater(meta[0], 5)
                self.assertEqual(i, 1)

    def test_people_and_other_patches(self):
        """The coat fills known tiles. The patch without them must not hold it, and the fixed patch keeps the wall's swing."""
        with tempfile.TemporaryDirectory() as t, swap.object(cv2, 'CascadeClassifier', self.Detector), swap(f'{__name__}.WINDOWS', 1):
            for grid, w in read_video(self.drawn(Path(t), 598), regions(), True):
                tiles, _, borders = chosen(grid, w['counts'], w['boxes'])
                ys, xs = np.divmod(grid.at, grid.shape[1])
                coat = ((2*ys >= 330) & (2*xs >= 24) & (2*xs < 616) | (abs(2*xs-320) < 100) & (abs(2*ys-210) < 110)).astype(float)
                colour, share = pooled(w['sums'], w['counts'], grid.size, tiles)
                w.update(borders=borders, tiles=tiles)
                got = look(grid, w, dict(tiles=tiles), np.repeat(coat[None], 5, 0), w)
        self.assertTrue(0 < got['person'] < .5)
        self.assertGreater(got['face_on_person'], .99)
        self.assertLess(got['skin'], .02)
        self.assertTrue(0 < got['clear_tiles'] < tiles.sum())
        self.assertEqual(np.nansum(got['by_tile']*(1-got['below'])*tiles), 0)
        swing = lambda c: abs(A.segments(A.view(wall_of(c))['rel'][:, 1:2], 1, 1.5)[0, 0])
        self.assertGreater(swing(got['clear']), 1.02*swing(colour))        # the coat does not swing, so the patch without it swings more
        self.assertGreater(swing(got['fixed']), .5*swing(got['clear']))

    def test_a_lamp_through_pixels_keeps_its_swing(self):
        with tempfile.TemporaryDirectory() as t, swap.object(cv2, 'CascadeClassifier', self.Detector), swap(f'{__name__}.WINDOWS', 1), swap(f'{__name__}.LIGHTS', ('green',)):
            path, plain = self.drawn(Path(t), 598), []
            for grid, w in read_video(path, regions(), True):
                w['tiles'], _, w['borders'] = chosen(grid, w['counts'], w['boxes'])
                w['pixels'] = None
                plain.append(w)
            wave = np.sin(A.TAU*2.1*np.arange(FRAMES)/FPS)
            lit = lamps_over(path, Path(t), grid, plain, dict(green=[(126., wave, .02, .5)]), 'yuv420p')
            base = pooled(plain[0]['sums'], plain[0]['counts'], grid.size, plain[0]['tiles'])[0]
            self.assertFalse(list(Path(t).glob('*.mp4')))
        at = lambda c: A.segments(A.view(wall_of(c))['rel'], 1, 2.1)[0]
        ideal = at(base*(1+.01*wave[:, None]*np.array(A.COLOURS['green'])))-at(base)
        for how, low in (('pixels', .97), (28, .5)):
            _, wall = lit['green', how]
            gain = ((at(wall[0])-at(base))*ideal.conj()).sum().real/A.power(ideal)
            self.assertTrue(low < gain < 1.1, (how, gain))
        shape = profile(640, plain[0]['boxes'], plain[0]['borders'], .25)
        self.assertEqual((shape[0], shape[-1], shape[320]), (.25, .25, 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('index').add_argument('--to', type=Path, required=True)
    p, q = sub.add_parser('study'), sub.add_parser('summary')
    p.add_argument('rank', type=int, nargs='+')
    p.add_argument('--index', type=Path, required=True)
    p.add_argument('--person', type=Path, required=True)
    for r in (p, q):
        r.add_argument('--held', type=Path, required=True)
        r.add_argument('--mine', type=Path, required=True)
    sub.add_parser('selftest').add_argument('--source', type=Path, required=True)
    a = parser.parse_args()
    if a.command == 'selftest':
        Selftest.source = a.source
        done = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Selftest))
        raise SystemExit(not done.wasSuccessful())
    print(json.dumps(globals()['cmd_'+a.command](a), indent=1, default=lambda v: v.item()))


if __name__ == '__main__':
    main()
