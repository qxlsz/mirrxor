"""Deterministic single-pass 15-ROI face + stationary non-skin background patch extractor.

Preserves the exact pulse/video.py + v07/prepare_fit.py 15-ROI face arrays and flags bit-for-bit
in `patch-{rank}-{codec}.npz` while simultaneously writing a deterministic non-skin outer-margin
background sidecar `bg-{rank}-{codec}.npz`.

Background extraction rule (locked prior to any FIT access):
  1. Partition each frame (excluding a 2% outer codec border) into a fixed GRID_ROWS x GRID_COLS
     (6 x 12 = 72) stationary spatial tile grid.
  2. Within every tile (stride-2 subsampled for speed while keeping > 10^4 pixels on HD frames),
     compute valid non-skin, non-clipped pixels:
       - Non-clipped: 12 < R, G, B < 248
       - Non-skin (conservative BT.601 YCbCr + R-G margin that rejects light & dark skin while
         retaining neutral and warm beige/cream walls):
           Cb = 128 - 0.168736*R - 0.331264*G + 0.500000*B
           Cr = 128 + 0.500000*R - 0.418688*G - 0.081312*B
           is_skin = (77 <= Cb <= 127) & (140 <= Cr <= 173) & ((R - G) > 15) & (R > B)
  3. Over each 20-second window (598 frames), take the union envelope of all detected face boxes
     expanded horizontally by +/-0.60*a and vertically by [-0.50*b, +1.10*b]:
       x_min = min(x_t - 0.60*a_t), x_max = max(x_t + 1.60*a_t)
       y_min = min(y_t - 0.50*b_t), y_max = max(y_t + 1.10*b_t)
  4. Select the FIXED set of tiles for the entire 20 s window whose horizontal bounds lie strictly
     outside [x_min, x_max] (left outer margin: tile_x1 <= x_min; right outer margin:
     tile_x0 >= x_max) and vertically overlap [y_min, y_max], keeping tiles whose window-mean
     valid pixel fraction is >= MIN_TILE_VALID_FRAC (0.25).
     If zero left/right tiles qualify, fall back to top-row tiles strictly above y_min
     (tile_y1 <= y_min) with window-mean valid fraction >= 0.25.
  5. Because the selected tile coordinates are 100% stationary over the entire 20 s window, subtle
     head/box sway cannot couple into background RGB via moving rectangle boundaries.
  6. For each frame t, pool (sum_R, sum_G, sum_B) and n_valid across the selected stationary tiles;
     if n_valid >= MIN_VALID_PIXELS (64 at stride 2, >= 256 full-res pixels), record mean RGB and
     bg_valid_frac = n_valid / n_total; else record [nan, nan, nan] and 0.0.
"""
from itertools import islice
from pathlib import Path

import av
import cv2
import numpy as np

import video

cv2.setNumThreads(1)

GRID_ROWS = 6
GRID_COLS = 12
BORDER_FRAC = 0.02
EXPAND_X = 0.60
EXPAND_Y_TOP = 0.50
EXPAND_Y_BOT = 1.10
MIN_TILE_VALID_FRAC = 0.25
MIN_VALID_PIXELS = 64
STRIDE = 2


def _face_regions_15():
    """Exact 15-ROI list used by v07/prepare_fit.py (3 main ROIs + 12 2x2 sub-cells)."""
    cells = []
    for x, y, right, bottom in video.REGIONS:
        dx, dy = (right - x) / 2, (bottom - y) / 2
        cells.extend((x + i * dx, y + j * dy, x + (i + 1) * dx, y + (j + 1) * dy)
                     for j in range(2) for i in range(2))
    return list(video.REGIONS) + cells


def _tile_bounds(h, w):
    """Fixed pixel bounds (y0, y1, x0, x1) for each tile inside the 2% outer codec border."""
    mx = max(2, int(BORDER_FRAC * w)) if w >= 40 else 0
    my = max(2, int(BORDER_FRAC * h)) if h >= 40 else 0
    ys = np.linspace(my, max(my + 1, h - my), GRID_ROWS + 1).astype(int)
    xs = np.linspace(mx, max(mx + 1, w - mx), GRID_COLS + 1).astype(int)
    return ys, xs


def _tile_stats(rgb, ys, xs):
    """Per-tile valid non-skin, non-clipped RGB sum (R, C, 3), valid count (R, C), total (R, C)."""
    sub = rgb[::STRIDE, ::STRIDE]
    r = sub[:, :, 0].astype(np.float32)
    g = sub[:, :, 1].astype(np.float32)
    b = sub[:, :, 2].astype(np.float32)

    non_clip = (r > 12.0) & (g > 12.0) & (b > 12.0) & (r < 248.0) & (g < 248.0) & (b < 248.0)
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.500000 * b
    cr = 128.0 + 0.500000 * r - 0.418688 * g - 0.081312 * b
    is_skin = (cb >= 77.0) & (cb <= 127.0) & (cr >= 140.0) & (cr <= 173.0) & ((r - g) > 15.0) & (r > b)
    valid = non_clip & (~is_skin)

    # Vectorized accumulation over the 6x12 tile grid via 2D integral images.
    sh, sw = valid.shape
    ys_s = np.clip((ys + STRIDE - 1) // STRIDE, 0, sh)
    xs_s = np.clip((xs + STRIDE - 1) // STRIDE, 0, sw)

    vf = valid.astype(np.float64)
    # 4 channels: R*v, G*v, B*v, v
    stack = np.empty((sh + 1, sw + 1, 4), dtype=np.float64)
    stack[0, :, :] = 0.0
    stack[:, 0, :] = 0.0
    stack[1:, 1:, 0] = r * vf
    stack[1:, 1:, 1] = g * vf
    stack[1:, 1:, 2] = b * vf
    stack[1:, 1:, 3] = vf
    np.cumsum(stack, axis=0, out=stack)
    np.cumsum(stack, axis=1, out=stack)

    y0, y1 = ys_s[:-1, None], ys_s[1:, None]
    x0, x1 = xs_s[None, :-1], xs_s[None, 1:]
    box_sum = stack[y1, x1] - stack[y0, x1] - stack[y1, x0] + stack[y0, x0]  # (R, C, 4)
    rgb_sum = box_sum[:, :, :3]
    valid_cnt = box_sum[:, :, 3]
    total_cnt = ((ys_s[1:] - ys_s[:-1])[:, None] * (xs_s[1:] - xs_s[:-1])[None, :]).astype(np.float64)
    return rgb_sum, valid_cnt, total_cnt


def _select_window_bg(tile_rgb, tile_valid, tile_total, boxes, ys, xs, h, w):
    """Aggregate stationary outer-margin background tiles over a 20 s window."""
    n_frames = len(tile_rgb)
    valid_boxes = [b for b in boxes if b is not None]
    if not valid_boxes:
        return (np.full((n_frames, 3), np.nan, dtype=np.float64),
                np.zeros(n_frames, dtype=np.float64),
                np.array([0.0, 0.0, 0.0, 0.0], dtype=np.float64))

    arr = np.asarray(valid_boxes, dtype=np.float64)
    x_min = float(np.min(arr[:, 0] - EXPAND_X * arr[:, 2]))
    x_max = float(np.max(arr[:, 0] + (1.0 + EXPAND_X) * arr[:, 2]))
    y_min = float(np.min(arr[:, 1] - EXPAND_Y_TOP * arr[:, 3]))
    y_max = float(np.max(arr[:, 1] + EXPAND_Y_BOT * arr[:, 3]))

    # Tile mean valid fraction across the window
    denom = np.maximum(tile_total, 1.0)
    mean_vfrac = (tile_valid / denom).mean(axis=0)  # (R, C)

    tx0, tx1 = xs[:-1], xs[1:]
    ty0, ty1 = ys[:-1], ys[1:]

    vert_ok = (ty1 > max(0.0, y_min)) & (ty0 < min(float(h), y_max))
    left_ok = tx1 <= x_min
    right_ok = tx0 >= x_max

    left_mask = vert_ok[:, None] & left_ok[None, :] & (mean_vfrac >= MIN_TILE_VALID_FRAC)
    right_mask = vert_ok[:, None] & right_ok[None, :] & (mean_vfrac >= MIN_TILE_VALID_FRAC)
    sel = left_mask | right_mask
    fallback_top = 0.0

    if not sel.any():
        top_ok = ty1 <= y_min
        sel = top_ok[:, None] & np.ones((1, GRID_COLS), dtype=bool) & (mean_vfrac >= MIN_TILE_VALID_FRAC)
        fallback_top = 1.0 if sel.any() else 0.0

    if not sel.any():
        return (np.full((n_frames, 3), np.nan, dtype=np.float64),
                np.zeros(n_frames, dtype=np.float64),
                np.array([0.0, 0.0, 0.0, 0.0], dtype=np.float64))

    sel_flat = sel.reshape(-1)
    rgb_sum = tile_rgb.reshape(n_frames, -1, 3)[:, sel_flat, :].sum(axis=1)  # (T, 3)
    v_cnt = tile_valid.reshape(n_frames, -1)[:, sel_flat].sum(axis=1)        # (T,)
    t_cnt = tile_total.reshape(n_frames, -1)[:, sel_flat].sum(axis=1)        # (T,)

    bg_rgb = np.full((n_frames, 3), np.nan, dtype=np.float64)
    bg_vf = np.zeros(n_frames, dtype=np.float64)
    good = v_cnt >= MIN_VALID_PIXELS
    bg_rgb[good] = rgb_sum[good] / v_cnt[good, None]
    bg_vf[good] = v_cnt[good] / np.maximum(t_cnt[good], 1.0)
    meta = np.array([float(sel.sum()), float(left_mask.sum()), float(right_mask.sum()), fallback_top],
                    dtype=np.float64)
    return bg_rgb, bg_vf, meta


def frames_with_bg(path, rate_override=None):
    """Exact mirror of pulse/video.frames yielding (t, colors_15, flags, box, tile_stats, h, w)."""
    regions_15 = _face_regions_15()
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    box = prev = origin = last = None
    detect_at = 0
    ys = xs = None
    with av.open(str(Path(path).resolve()), options={"protocol_whitelist": "file"}) as container:
        for index, frame in enumerate(container.decode(video=0)):
            if frame.time is None or (last is not None and frame.time <= last):
                raise ValueError("Missing or unordered timestamps")
            last = frame.time
            if origin is None:
                origin = last
            t = index / rate_override if rate_override else last - origin
            rgb = frame.to_ndarray(format="rgb24")
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            h, w = gray.shape
            if ys is None:
                ys, xs = _tile_bounds(h, w)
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
                if min(h, w) < 120 or video.blockiness(gray) > 6:
                    flags.add("compression_or_low_resolution")
            colors = None
            if box is not None:
                x, y, a, b = box
                if a < 64:
                    flags.add("compression_or_low_resolution")
                colors = np.array([cv2.mean(rgb[int(y + j * b):int(y + l * b), int(x + i * a):int(x + k * a)])[:3]
                                   for i, j, k, l in regions_15])
            tstats = _tile_stats(rgb, ys, xs)
            yield t, colors, flags, None if box is None else box.copy(), tstats, ys, xs, h, w


def windows_with_bg(path, rate_override=None):
    start, batch = 0, []
    for sample in frames_with_bg(path, rate_override):
        if sample[0] >= start + video.WINDOW:
            yield start, start + video.WINDOW, batch
            start = int(sample[0] // video.WINDOW) * video.WINDOW
            batch = []
        batch.append(sample)
    if batch:
        yield start, min(start + video.WINDOW, batch[-1][0] + 1 / 30), batch


def extract_video(path, patch_dest, bg_dest, rate_override=29.9, n_windows=8, expected_len=598):
    """Extract identical 15-ROI patch-*.npz and deterministic non-skin sidecar bg-*.npz."""
    patch_rows = []
    bg_arrays = {}
    for j, (_, _, batch) in enumerate(islice(windows_with_bg(path, rate_override), n_windows)):
        if expected_len is not None and len(batch) != expected_len:
            raise ValueError("Unexpected window")
        patch_rows.append(np.stack([c if c is not None else np.full((15, 3), np.nan)
                                    for _, c, _, _, _, _, _, _, _ in batch]))
        patch_rows.append(np.array(sorted(set().union(*(f for _, _, f, _, _, _, _, _, _ in batch))), dtype=str))

        tile_rgb = np.stack([s[4][0] for s in batch])
        tile_valid = np.stack([s[4][1] for s in batch])
        tile_total = np.stack([s[4][2] for s in batch])
        boxes = [s[3] for s in batch]
        ys, xs, h, w = batch[0][5], batch[0][6], batch[0][7], batch[0][8]
        bg_rgb, bg_vf, meta = _select_window_bg(tile_rgb, tile_valid, tile_total, boxes, ys, xs, h, w)
        bg_arrays[f'bg_rgb_{j}'] = bg_rgb
        bg_arrays[f'bg_valid_frac_{j}'] = bg_vf
        bg_arrays[f'bg_meta_{j}'] = meta

    if len(patch_rows) != 2 * n_windows:
        raise ValueError("Short recording")
    np.savez(patch_dest, *patch_rows)
    np.savez(bg_dest, **bg_arrays)
