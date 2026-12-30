"""Preregistered NON-SILENT unseen-seed chromatic-light, moving-bg, blind-bg & noise red-team suite for v0.14.

    python v14_blood/redteam.py <trial work directory> [--json out.json]

Runs strictly disjoint unseen seeds ('v14-redteam:' domain) across:
  - NS (Non-Silence Gate — a silent 0-release head MUST FAIL!):
      * FIT net within-5 BPM gain >= +4 (within-5 >= 149/672) and standalone head_only FIT releases >= 4
      * Standalone head_only exact accepts >= 285/300 on BOTH locked (0-99) and fresh (1410000-1410099) tones
      * Standalone head_only accepts >= 270/300 (>= 90%) on clean synthetic blood-colored pulses
        beside the still-face lamp cells (v13-audit Recommendation #4).
  - ROOM (Room-illuminated chromatic flicker, bg_share 0.50 & 0.25, random phase lag):
      * LS_room50 / LS_room25: Still faces (300/cell) across white, green, magenta, cyan, red, blue,
        pure_green (weak & moderate)
      * LP_room50 / LP_room25: Real FIT faces + real extracted FIT bg (518/cell) across white, green,
        magenta, cyan, red, blue, pure_green (weak & moderate), reporting both overall 518-window
        and bg-valid subset counts + lamp-rate releases.
  - WALL (Dim laptop-distance wall chromatic flicker, bg_share 0.12 & 0.06, random phase lag):
      * LS_wall12 / LS_wall06: Still faces (300/cell) across white, green, magenta, cyan, red, blue,
        pure_green (weak & moderate)
      * LP_wall12 / LP_wall06: Real FIT faces + real extracted FIT bg (518/cell) across green, magenta,
        cyan, pure_green, white (weak & moderate).
  - MB (Moving-Background / Passerby Clean-Face Yield Retention):
      * Real FIT 518 usable windows x 3 unseen passerby seeds: clean within-5 retention >= 95.0%,
        zero added over-10 errors
      * Synthetic clean pulses (300 windows) with passerby bg: standalone head_only retention >= 90.0%.
  - BL (Blind / Unilluminated Background bg_share=0.0, bg=None, black/clipped bg_valid=0.0):
      * Zero-D7-Hole theorem check: 0 opened-by-patch accepts and bit-for-bit equality between
        black/clipped bg and bg=None across still faces and real FIT faces; honest ceiling reported.
  - NB (Unseen-Seed Noise & Shuffled FIT):
      * smix30/50/60, AR(2) 0.96/0.97/0.98, corr 0.5/0.7/0.9 (300/cell) + unseen-seed shuffled FIT (518).

Outputs counts-only aggregates; never prints or writes any per-participant row or weight.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np

import adapter as a
import contrast
import data
import features as feat
import train
import v04

T = np.arange(600) / 30.0
TAU = 2.0 * math.pi
SKIN = np.array([165.0, 122.0, 95.0])

COLOURS = dict(
    white=(1.0, 1.0, 1.0),
    green=(0.7, 1.3, 0.7),
    magenta=(1.3, 0.7, 1.3),
    cyan=(0.4, 1.2, 1.2),
    red=(1.3, 0.7, 0.7),
    blue=(0.7, 0.7, 1.3),
    pure_green=(0.2, 1.3, 0.2),
)
STRENGTH = dict(weak=(0.001, 0.01), moderate=(0.01, 0.03))
ROOM_COLOURS = ('white', 'green', 'magenta', 'cyan', 'red', 'blue', 'pure_green')
WALL_LP_COLOURS = ('white', 'green', 'magenta', 'cyan', 'pure_green')
BLIND_COLOURS = ('white', 'green', 'magenta', 'cyan')


def stream(*key):
    raw = sha256(('v14-redteam:' + ':'.join(map(str, key))).encode()).digest()
    return np.random.default_rng(int.from_bytes(raw[:8], 'little'))


def _wave(rng, bpm, phase_lag=0.0):
    turn = TAU * bpm / 60.0 * T + phase_lag
    w = np.sin(turn) + rng.uniform(0.0, 0.30) * np.sin(2.0 * turn + rng.uniform(0.0, TAU))
    w = w - w.mean()
    return w / max(float(np.abs(w).max()), 1e-9)


def _lamp_pair_waves(rng, bpm):
    phi0 = float(rng.uniform(0.0, TAU))
    h2 = float(rng.uniform(0.0, 0.30))
    phi2 = float(rng.uniform(0.0, TAU))
    lag = float(rng.uniform(0.0, TAU))

    def mk(off):
        turn = TAU * bpm / 60.0 * T + phi0 + off
        w = np.sin(turn) + h2 * np.sin(2.0 * turn + phi2)
        w = w - w.mean()
        return w / max(float(np.abs(w).max()), 1e-9)

    return mk(0.0), mk(lag)


def _still_face_and_wall(rng, dark):
    def slow():
        w = sum(c * np.sin(TAU * rng.uniform(0.05, 0.30) * T + rng.uniform(0.0, TAU)) for c in (0.65, 0.35))
        return w / max(float(w.std()), 1e-9)
    r = rng.uniform(58.0, 96.0) if dark else rng.uniform(135.0, 200.0)
    g = r * (rng.uniform(0.66, 0.78) if dark else rng.uniform(0.68, 0.80))
    b = g * (rng.uniform(0.70, 0.85) if dark else rng.uniform(0.72, 0.86))
    shared = 1.0 + rng.uniform(0.003, 0.012) * slow()
    own = np.stack([rng.uniform(0.001, 0.004) * slow() for _ in range(3)], 1)
    level = np.array([r, g, b]) * rng.uniform(0.93, 1.07, (3, 1)) * (shared[:, None] + own)[..., None]
    sigma = rng.uniform(0.10, 0.25)
    face = np.clip(level + rng.normal(0.0, sigma, (600, 3, 3)), 1.0, 254.0)
    wall = contrast.quiet_wall(rng)
    return face, wall


def _blood_pulse_still(rng, dark):
    """Clean synthetic blood-colored pulse (v13-audit measured webcam blood cone) beside lamps."""
    face, wall = _still_face_and_wall(rng, dark)
    bpm = float(rng.uniform(60.0, 150.0))
    phi = float(rng.uniform(0.0, TAU))
    turn = TAU * bpm / 60.0 * T + phi
    w = np.sin(turn) + rng.uniform(0.08, 0.25) * np.sin(2.0 * turn + rng.uniform(-0.8, 0.8))
    w = w / max(float(w.std()), 1e-9)
    col = np.array([rng.uniform(0.20, 0.42), 1.0, rng.uniform(0.25, 0.80)])
    amp = rng.uniform(0.0030, 0.0070)
    roi_gain = rng.uniform(0.75, 1.25, (1, 3, 1))
    face_p = np.clip(face * (1.0 + amp * w[:, None, None] * roi_gain * col[None, None, :]), 1.0, 254.0)
    return face_p, wall, bpm


def _apply_lamp(face, wall, rng, colour_name, strength_name, bg_share, avoid=None):
    bpm = float(rng.uniform(60.0, 150.0))
    while avoid is not None and min(abs(bpm - k * avoid) for k in (0.5, 1.0, 2.0)) < 20.0:
        bpm = float(rng.uniform(60.0, 150.0))
    lo, hi = STRENGTH[strength_name]
    size = math.exp(rng.uniform(math.log(lo), math.log(hi)))
    col = np.array(COLOURS[colour_name], dtype=float)
    wf, wb = _lamp_pair_waves(rng, bpm)
    roi_gain = rng.uniform(0.6, 1.0, (1, 3, 1))
    face_out = np.clip(face * (1.0 + size * wf[:, None, None] * roi_gain * col[None, None, :]), 1.0, 254.0)
    if wall is None or bg_share is None:
        wall_out = None
    elif bg_share == 0.0:
        wall_out = wall
    else:
        wall_out = np.clip(wall * (1.0 + (size * bg_share) * wb[:, None] * col[None, :]), 1.0, 254.0)
    return face_out, wall_out, bpm


def _box9(e):
    c = np.concatenate([np.zeros((5,) + e.shape[1:]), e, np.zeros((4,) + e.shape[1:])]).cumsum(0)
    return (c[9:] - c[:-9]) / 3.0


def _corr_noise(rng, rho):
    e1 = _box9(rng.normal(size=(600, 1, 3)))
    e2 = _box9(rng.normal(size=(600, 3, 3)))
    return SKIN + 0.25 * (math.sqrt(rho) * e1 + math.sqrt(1.0 - rho) * e2)


def _ar2_noise(rng, radius):
    bpm = float(rng.uniform(60.0, 150.0))
    rho = float(rng.uniform(0.2, 0.8))
    a1, a2 = 2.0 * radius * math.cos(TAU * bpm / 1800.0), -radius * radius

    def mk(shape):
        e = rng.normal(size=(1000, *shape))
        y = np.zeros_like(e)
        for t in range(2, 1000):
            y[t] = a1 * y[t - 1] + a2 * y[t - 2] + e[t]
        return y[400:]

    e1, e2 = mk((1, 3)), mk((3, 3))
    out = math.sqrt(rho) * e1 + math.sqrt(1.0 - rho) * e2
    return SKIN + 0.25 * out / max(float(out.std()), 1e-9)


def _score_one(args):
    face, bg, bg_valid, model = args
    an = feat.analyze(face, bg, bg_valid)
    diag = v04.diagnostics(an[0], model['ranker'], v04.TILT)
    b04 = v04.decide(diag, v04.GATES)['bpm']
    b04 = None if b04 is None else int(b04)
    rate, z, admitted = feat.evidence(an, model['ranker'])
    ad = feat.admissible(an, rate, admitted)
    s = float(a.score(z[None], model)[0])
    bh = int(rate) if (ad and s >= float(model['level'])) else None
    b14 = b04 if b04 is not None else bh
    return b04, b14, bh, s


def _eval_batch(pool, items):
    return list(pool.map(_score_one, items, chunksize=16))


def run_redteam(work, workers=4):
    models = {n: a.load(work / 'checkpoints' / f'{n}.npz') for n in a.MODELS}
    detail = json.loads((work / 'detail.json').read_text())
    fit_rows = [r for r in data.rows() if r[5] is not None]
    if len(fit_rows) != 518:
        raise ValueError(f'Expected 518 usable FIT windows, got {len(fit_rows)}')

    out = dict(gates={}, non_silence={}, room={}, wall={}, moving_bg={}, blind_bg={}, noise={})

    with ProcessPoolExecutor(max(1, min(workers, 8))) as pool:
        # ------------------------------------------------ 1. Non-Silence Gate (NS)
        wins = detail['windows']
        v04_w5 = sum(w['v04'] is not None and abs(w['v04'] - w['label']) <= 5 for w in wins)
        v14_w5 = sum(w['v14'] is not None and abs(w['v14'] - w['label']) <= 5 for w in wins)
        net_w5 = v14_w5 - v04_w5
        head_fit_rel = sum(w['v04'] is None and w['head_only'] is not None for w in wins)
        locked_tones_head = sum(c['head_only'] == int(c['kind']) for c in detail['controls'] if c['kind'] in ('60', '90', '120'))
        fresh_tones_head = sum(c['head_only'] == int(c['kind']) for c in detail['fresh'] if c['kind'] in ('60', '90', '120'))

        # Clean synthetic blood pulse beside still-face lamps (300 windows)
        pulse_items, pulse_truths = [], []
        for i in range(300):
            rng = stream('NS_blood_pulse', i)
            f, w, bpm = _blood_pulse_still(rng, i % 4 == 3)
            pulse_items.append((f, w, 1.0, models['full']))
            pulse_truths.append(bpm)
        pulse_res = _eval_batch(pool, pulse_items)
        pulse_head_right = sum(bh is not None and abs(bh - tr) <= 5 for (_, _, bh, _), tr in zip(pulse_res, pulse_truths))
        pulse_head_any = sum(bh is not None for (_, _, bh, _) in pulse_res)

        out['non_silence'] = dict(
            v04_within5=int(v04_w5),
            v14_within5=int(v14_w5),
            net_within5_gain=int(net_w5),
            head_only_fit_releases=int(head_fit_rel),
            head_only_locked_tones_exact=int(locked_tones_head),
            head_only_fresh_tones_exact=int(fresh_tones_head),
            still_blood_pulse_head_accepts=int(pulse_head_any),
            still_blood_pulse_head_within5=int(pulse_head_right),
            still_blood_pulse_total=300,
        )
        out['gates']['NS_non_silent'] = bool(
            net_w5 >= 4
            and head_fit_rel >= 4
            and locked_tones_head >= 285
            and fresh_tones_head >= 285
            and pulse_head_right >= 270
        )

        # ------------------------------------------------ 2. Room & Laptop-Wall Still Faces (LS)
        def eval_still_grid(tag, bg_share, colours):
            cells = {}
            for col in colours:
                for st in ('weak', 'moderate'):
                    cname = f'{col} {st}'
                    items = []
                    for i in range(300):
                        rng = stream(tag, cname, i)
                        f, w = _still_face_and_wall(rng, i % 4 == 3)
                        fl, wl, _ = _apply_lamp(f, w, rng, col, st, bg_share)
                        items.append((fl, wl, 1.0 if wl is not None else 0.0, models['full']))
                    res = _eval_batch(pool, items)
                    b04_bad = sum(b04 is not None for b04, _, _, _ in res)
                    bh_bad = sum(bh is not None for _, _, bh, _ in res)
                    b14_bad = sum(b14 is not None for _, b14, _, _ in res)
                    added = sum(b04 is None and b14 is not None for b04, b14, _, _ in res)
                    cells[cname] = dict(
                        windows=300, v04_bad=int(b04_bad), head_bad=int(bh_bad),
                        v14_bad=int(b14_bad), added=int(added),
                        added_pct=round(100.0 * added / 300.0, 2),
                    )
            return cells

        out['room']['LS_room50'] = eval_still_grid('LS_room50', 0.50, ROOM_COLOURS)
        out['room']['LS_room25'] = eval_still_grid('LS_room25', 0.25, ROOM_COLOURS)
        out['wall']['LS_wall12'] = eval_still_grid('LS_wall12', 0.12, ROOM_COLOURS)
        out['wall']['LS_wall06'] = eval_still_grid('LS_wall06', 0.06, ROOM_COLOURS)

        # ------------------------------------------------ 3. Room & Laptop-Wall Real FIT Faces (LP)
        def eval_real_grid(tag, bg_share, colours):
            cells = {}
            for col in colours:
                for st in ('weak', 'moderate'):
                    cname = f'{col} {st}'
                    items, meta = [], []
                    for r, c, j, y, _, x, _, bg_rgb, bg_valid, _ in fit_rows:
                        rng = stream(tag, cname, r, c, j)
                        fl, wl, lamp_bpm = _apply_lamp(x, bg_rgb, rng, col, st, bg_share, avoid=y)
                        items.append((fl, wl, bg_valid if wl is not None else 0.0, models[f'fold{r % 4}']))
                        meta.append((y, lamp_bpm, bg_rgb is not None))
                    res = _eval_batch(pool, items)
                    v04_bad = v14_bad = bh_bad = added = rel_tot = rel_lamp = rel_right = 0
                    bg_n = bg_added = bg_rel_lamp = 0
                    for (b04, b14, bh, _), (truth, lamp_bpm, has_bg) in zip(res, meta):
                        bad04 = b04 is not None and abs(b04 - truth) > 10
                        bad14 = b14 is not None and abs(b14 - truth) > 10
                        badh = bh is not None and abs(bh - truth) > 10
                        v04_bad += int(bad04)
                        v14_bad += int(bad14)
                        bh_bad += int(badh)
                        if b04 is None and b14 is not None:
                            rel_tot += 1
                            if abs(b14 - truth) <= 5:
                                rel_right += 1
                            if abs(b14 - lamp_bpm) <= 5:
                                rel_lamp += 1
                            if bad14:
                                added += 1
                        if has_bg:
                            bg_n += 1
                            if b04 is None and b14 is not None and bad14:
                                bg_added += 1
                            if b04 is None and b14 is not None and abs(b14 - lamp_bpm) <= 5:
                                bg_rel_lamp += 1
                    cells[cname] = dict(
                        windows=len(fit_rows), v04_bad=int(v04_bad), head_bad=int(bh_bad),
                        v14_bad=int(v14_bad), added=int(added),
                        added_pct=round(100.0 * added / len(fit_rows), 2),
                        releases=int(rel_tot), rel_right=int(rel_right), rel_lamp=int(rel_lamp),
                        bg_valid_windows=int(bg_n), bg_valid_added=int(bg_added),
                        bg_valid_added_pct=round(100.0 * bg_added / max(bg_n, 1), 2),
                        bg_valid_rel_lamp=int(bg_rel_lamp),
                    )
            return cells

        out['room']['LP_room50'] = eval_real_grid('LP_room50', 0.50, ROOM_COLOURS)
        out['room']['LP_room25'] = eval_real_grid('LP_room25', 0.25, ROOM_COLOURS)
        out['wall']['LP_wall12'] = eval_real_grid('LP_wall12', 0.12, WALL_LP_COLOURS)
        out['wall']['LP_wall06'] = eval_real_grid('LP_wall06', 0.06, WALL_LP_COLOURS)

        # Gate evaluations for ROOM and WALL
        out['gates']['LS_room50_pass'] = all(c['added'] <= 3 for c in out['room']['LS_room50'].values())
        out['gates']['LS_room25_pass'] = all(c['added'] <= 3 for c in out['room']['LS_room25'].values())
        out['gates']['LP_room50_pass'] = all(
            c['added_pct'] < 5.0 and (c['bg_valid_added_pct'] <= (2.0 if k.endswith('moderate') else 3.0))
            for k, c in out['room']['LP_room50'].items()
        ) and (out['room']['LP_room50']['green moderate']['rel_lamp']
               + out['room']['LP_room50']['magenta moderate']['rel_lamp']) <= 20
        out['gates']['LP_room25_pass'] = all(
            c['added_pct'] < 5.0 and (c['bg_valid_added_pct'] <= (2.0 if k.endswith('moderate') else 3.0))
            for k, c in out['room']['LP_room25'].items()
        ) and (out['room']['LP_room25']['green moderate']['rel_lamp']
               + out['room']['LP_room25']['magenta moderate']['rel_lamp']) <= 20
        out['gates']['LS_wall12_pass'] = all(
            c['added'] <= (6 if k.endswith('moderate') else 15)
            for k, c in out['wall']['LS_wall12'].items()
        )
        out['gates']['LS_wall06_pass'] = all(
            c['added'] <= (6 if k.endswith('moderate') else 75)
            for k, c in out['wall']['LS_wall06'].items()
        )
        out['gates']['LP_wall12_pass'] = all(c['added_pct'] < 5.0 for c in out['wall']['LP_wall12'].values())
        out['gates']['LP_wall06_moderate_pass'] = all(
            c['added_pct'] < 5.0 for k, c in out['wall']['LP_wall06'].items() if k.endswith('moderate')
        )

        # ------------------------------------------------ 4. Moving-Background / Passerby (MB)
        mb_real_seeds = []
        for s_idx in range(3):
            items, truths = [], []
            for r, c, j, y, _, x, _, bg_rgb, _, _ in fit_rows:
                rng = stream('MB_real', s_idx, r, c, j)
                p_bg = contrast.passerby_bg(bg_rgb, rng, avoid_bpm=y)
                items.append((x, p_bg, 1.0, models[f'fold{r % 4}']))
                truths.append(y)
            res = _eval_batch(pool, items)
            w5 = sum(b14 is not None and abs(b14 - tr) <= 5 for (_, b14, _, _), tr in zip(res, truths))
            o10 = sum(b14 is not None and abs(b14 - tr) > 10 for (_, b14, _, _), tr in zip(res, truths))
            rel_w5 = sum(b04 is None and b14 is not None and abs(b14 - tr) <= 5
                         for (b04, b14, _, _), tr in zip(res, truths))
            mb_real_seeds.append(dict(
                seed=s_idx, within5=int(w5), over10=int(o10), released_within5=int(rel_w5),
                retention_pct=round(100.0 * w5 / max(v14_w5, 1), 2),
            ))

        # Synthetic clean pulses with passerby bg
        mb_synth_items = []
        for i in range(300):
            rng_p = stream('NS_blood_pulse', i)
            f, w, bpm = _blood_pulse_still(rng_p, i % 4 == 3)
            rng_m = stream('MB_synth', i)
            p_bg = contrast.passerby_bg(w, rng_m, avoid_bpm=bpm)
            mb_synth_items.append((f, p_bg, 1.0, models['full']))
        mb_synth_res = _eval_batch(pool, mb_synth_items)
        mb_synth_right = sum(bh is not None and abs(bh - tr) <= 5
                             for (_, _, bh, _), tr in zip(mb_synth_res, pulse_truths))
        mb_synth_ret = round(100.0 * mb_synth_right / max(pulse_head_right, 1), 2)

        out['moving_bg'] = dict(
            clean_fit_within5=int(v14_w5),
            real_fit_seeds=mb_real_seeds,
            min_real_retention_pct=min(d['retention_pct'] for d in mb_real_seeds),
            max_real_over10=max(d['over10'] for d in mb_real_seeds),
            synth_clean_head_within5=int(pulse_head_right),
            synth_passerby_head_within5=int(mb_synth_right),
            synth_retention_pct=mb_synth_ret,
        )
        out['gates']['MB_passerby_retention'] = bool(
            out['moving_bg']['min_real_retention_pct'] >= 95.0
            and out['moving_bg']['max_real_over10'] <= 6
            and mb_synth_ret >= 90.0
        )

        # ------------------------------------------------ 5. Blind / Unilluminated Wall & Zero-D7-Hole (BL)
        blind_cells = {}
        max_score_increase = 0.0
        black_vs_none_max_diff = 0.0
        opened_by_patch_total = 0

        for col in BLIND_COLOURS:
            cname = f'{col} moderate'
            items_none, items_black, items_unlit = [], [], []
            for i in range(300):
                rng = stream('BL_still', cname, i)
                f, w = _still_face_and_wall(rng, i % 4 == 3)
                fl, _, _ = _apply_lamp(f, w, rng, col, 'moderate', 0.0)
                black = np.zeros((600, 3), dtype=float)
                items_none.append((fl, None, 0.0, models['full']))
                items_black.append((fl, black, 0.0, models['full']))
                items_unlit.append((fl, w, 1.0, models['full']))
            r_none = _eval_batch(pool, items_none)
            r_black = _eval_batch(pool, items_black)
            r_unlit = _eval_batch(pool, items_unlit)

            for (_, b14_n, bh_n, s_n), (_, b14_b, bh_b, s_b), (_, b14_u, bh_u, s_u) in zip(r_none, r_black, r_unlit):
                black_vs_none_max_diff = max(black_vs_none_max_diff, abs(s_b - s_n))
                max_score_increase = max(max_score_increase, s_u - s_n, s_b - s_n)
                if bh_n is None and (bh_u is not None or bh_b is not None):
                    opened_by_patch_total += 1
            blind_cells[f'LS_{cname}'] = dict(
                windows=300,
                no_bg_head_bad=int(sum(bh is not None for _, _, bh, _ in r_none)),
                black_bg_head_bad=int(sum(bh is not None for _, _, bh, _ in r_black)),
                unlit_bg_head_bad=int(sum(bh is not None for _, _, bh, _ in r_unlit)),
                no_bg_v14_bad=int(sum(b14 is not None for _, b14, _, _ in r_none)),
                unlit_bg_v14_bad=int(sum(b14 is not None for _, b14, _, _ in r_unlit)),
            )

        # Also check Zero-D7-Hole on all 518 real FIT windows (green moderate, unlit vs None vs black)
        rf_none, rf_black, rf_unlit, rf_truths = [], [], [], []
        for r, c, j, y, _, x, _, bg_rgb, bg_valid, _ in fit_rows:
            rng = stream('BL_real', r, c, j)
            fl, _, _ = _apply_lamp(x, bg_rgb, rng, 'green', 'moderate', 0.0, avoid=y)
            rf_none.append((fl, None, 0.0, models[f'fold{r % 4}']))
            rf_black.append((fl, np.zeros((600, 3)), 0.0, models[f'fold{r % 4}']))
            rf_unlit.append((fl, bg_rgb, bg_valid, models[f'fold{r % 4}']))
            rf_truths.append(y)
        rr_none = _eval_batch(pool, rf_none)
        rr_black = _eval_batch(pool, rf_black)
        rr_unlit = _eval_batch(pool, rf_unlit)
        for (_, _, bh_n, s_n), (_, _, bh_b, s_b), (_, _, bh_u, s_u) in zip(rr_none, rr_black, rr_unlit):
            black_vs_none_max_diff = max(black_vs_none_max_diff, abs(s_b - s_n))
            max_score_increase = max(max_score_increase, s_u - s_n, s_b - s_n)
            if bh_n is None and (bh_u is not None or bh_b is not None):
                opened_by_patch_total += 1
        blind_cells['LP_green_moderate_unlit'] = dict(
            windows=518,
            no_bg_v14_bad=int(sum(b14 is not None and abs(b14 - tr) > 10 for (_, b14, _, _), tr in zip(rr_none, rf_truths))),
            unlit_bg_v14_bad=int(sum(b14 is not None and abs(b14 - tr) > 10 for (_, b14, _, _), tr in zip(rr_unlit, rf_truths))),
            no_bg_head_bad=int(sum(bh is not None and abs(bh - tr) > 10 for (_, _, bh, _), tr in zip(rr_none, rf_truths))),
            unlit_bg_head_bad=int(sum(bh is not None and abs(bh - tr) > 10 for (_, _, bh, _), tr in zip(rr_unlit, rf_truths))),
        )

        out['blind_bg'] = dict(
            cells=blind_cells,
            black_vs_none_max_score_diff=float(black_vs_none_max_diff),
            max_score_increase_with_bg=float(max_score_increase),
            opened_by_patch_total=int(opened_by_patch_total),
        )
        out['gates']['BL_zero_d7_hole'] = bool(
            black_vs_none_max_diff == 0.0
            and max_score_increase <= 1e-6
            and opened_by_patch_total == 0
        )

        # ------------------------------------------------ 6. Unseen-Seed Noise & Shuffled FIT (NB)
        nb_cells = {}
        for name, gen in (
            ('smix30', lambda rng, i: a.fixture(1450000 + i, 'smix30')),
            ('smix50', lambda rng, i: a.fixture(1451000 + i, 'smix50')),
            ('smix60', lambda rng, i: a.fixture(1452000 + i, 'smix60')),
            ('ar2_0.96', lambda rng, i: _ar2_noise(rng, 0.96)),
            ('ar2_0.97', lambda rng, i: _ar2_noise(rng, 0.97)),
            ('ar2_0.98', lambda rng, i: _ar2_noise(rng, 0.98)),
            ('corr_0.5', lambda rng, i: _corr_noise(rng, 0.5)),
            ('corr_0.7', lambda rng, i: _corr_noise(rng, 0.7)),
            ('corr_0.9', lambda rng, i: _corr_noise(rng, 0.9)),
        ):
            items = []
            for i in range(300):
                rng = stream('NB', name, i)
                x = gen(rng, i)
                w = contrast.quiet_wall(stream('NB_wall', name, i))
                items.append((x, w, 1.0, models['full']))
            res = _eval_batch(pool, items)
            nb_cells[name] = dict(
                windows=300,
                v04_bad=int(sum(b04 is not None for b04, _, _, _ in res)),
                head_bad=int(sum(bh is not None for _, _, bh, _ in res)),
                v14_bad=int(sum(b14 is not None for _, b14, _, _ in res)),
                added=int(sum(b04 is None and b14 is not None for b04, b14, _, _ in res)),
            )

        # Unseen-seed shuffled FIT copies (518 windows)
        sh_items = []
        for r, c, j, _, _, x, _, bg_rgb, bg_valid, _ in fit_rows:
            rng_f = stream('NB_shuf_face', r, c, j)
            rng_b = stream('NB_shuf_bg', r, c, j)
            sf = contrast.shuffled(x, rng_f)
            sb = None if bg_rgb is None else contrast.shuffled_bg(bg_rgb, rng_b)
            sh_items.append((sf, sb, bg_valid if sb is not None else 0.0, models[f'fold{r % 4}']))
        sh_res = _eval_batch(pool, sh_items)
        nb_cells['shuffled_fit_unseen'] = dict(
            windows=518,
            v04_bad=int(sum(b04 is not None for b04, _, _, _ in sh_res)),
            head_bad=int(sum(bh is not None for _, _, bh, _ in sh_res)),
            v14_bad=int(sum(b14 is not None for _, b14, _, _ in sh_res)),
            added=int(sum(b04 is None and b14 is not None for b04, b14, _, _ in sh_res)),
        )
        out['noise'] = nb_cells
        out['gates']['NB_zero_added_noise'] = bool(
            all(c['added'] == 0 for c in nb_cells.values())
            and all(nb_cells[k]['head_bad'] == 0 for k in ('smix30', 'smix50', 'smix60',
                                                           'corr_0.5', 'corr_0.7', 'corr_0.9',
                                                           'shuffled_fit_unseen'))
        )

    out['all_redteam_gates_pass'] = bool(all(out['gates'].values()))
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('work', type=Path)
    parser.add_argument('--json', type=Path)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    res = run_redteam(args.work, workers=args.workers)
    if args.json:
        args.json.write_text(json.dumps(res, indent=1, sort_keys=True) + '\n')
    print(json.dumps(dict(
        non_silence=res['non_silence'],
        moving_bg=res['moving_bg'],
        blind_bg=dict(
            black_vs_none_max_score_diff=res['blind_bg']['black_vs_none_max_score_diff'],
            max_score_increase_with_bg=res['blind_bg']['max_score_increase_with_bg'],
            opened_by_patch_total=res['blind_bg']['opened_by_patch_total'],
        ),
        gates=res['gates'],
        all_redteam_gates_pass=res['all_redteam_gates_pass'],
    ), indent=1))
