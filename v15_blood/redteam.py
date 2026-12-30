"""Preregistered NON-SILENT unseen-seed red-team suite for v0.15 (full pipeline vs v0.4).

    python v15_blood/redteam.py <trial work directory> [--json out.json] [--workers 4]

Locks EVERY mandatory red-team cell specified in v14-audit (a716b6e:v14_audit/AUDIT_REPORT.md)
and the v0.15 task specification, evaluating the FULL v0.15 pipeline (v0.4 + decoupled BloodTorch
face release head + unified coprime wall veto C8 & C5) on strictly disjoint unseen seeds
('v15-redteam:' domain):

  1. NS_non_silent (Explicit Non-Silence Gate — a silent 0-release head MUST FAIL):
       * FIT net within-5 BPM gain >= +4 (>= 149/672) AND active BloodTorch FIT releases
         surviving Stage 2 >= 5
       * Standalone head_only exact accepts >= 285/300 on BOTH locked (0-99) and fresh (1510000+) tones
       * Clean realistic synthetic blood pulse beside lamps (300 windows with realistic per-ROI
         shading drift and HRV drift where v0.4 abstains on ~69%): standalone head_only within-5
         >= 240/300 (>= 80%) AND full v0.15 within-5 >= 240/300.
  2. LP_mod_total_pass (Real FIT Faces under Moderate Lamps — ALL bad readings, NOT just added):
       * 7 colors (white, green, magenta, cyan, red, blue, pure_green) x 4 wall shares (6%, 12%, 25%, 50%)
         on all 518 usable real FIT windows + real extracted FIT walls + random phase lag
       * Hard PASS/FAIL: total v0.15 bad <= 8.0% at 6% share AND <= 5.0% at 12%/25%/50% share across ALL 7 colors.
  3. LS_mod_total_pass (Still Faces under Moderate Lamps — ALL bad readings):
       * 7 colors x 4 wall shares (6%, 12%, 25%, 50%), 300 still faces/cell, random phase lag
       * Hard PASS/FAIL: total v0.15 bad <= 4.0% (<= 12/300) and added <= 1.0% (<= 3/300) at 6% share;
         total v0.15 bad <= 1.0% (<= 3/300) and added <= 1/300 at 12%/25%/50% share.
  4. LP_weak_reduction_pass & LS_weak_reduction_pass (Weak Lamps near Pulse Strength 0.1%-1.0%):
       * 7 colors x 4 wall shares (6%, 12%, 25%, 50%) on BOTH real FIT (518/cell) and still faces (300/cell)
       * Hard PASS/FAIL LS_weak: added <= 3/300 across all 28 cells AND >= 50% total bad reduction at 25%
         share and >= 75% at 50% share for green/magenta/cyan/pure_green
       * Hard PASS/FAIL LP_weak: total v0.15 bad <= 25.0% at 12%, <= 18.0% at 25%, <= 15.0% at 50%
         for green/magenta/cyan.
  5. MB_unsteady_retention_pass (Moving/Unsteady Background, Passerby, Mains Flicker & Stranger-Wall Control):
       * Real FIT (518 windows x 3 unseen passerby seeds): min within-5 retention >= 95.0%, max over-10 <= 6
       * Synthetic realistic clean pulses (300 windows) + passerby_bg AND + unsteady_mains_bg (10 Hz
         mains flicker + >5% drift + >1% step): retention >= 93.0% on BOTH
       * Own-wall vs 20-stranger-wall false-veto audit on clean FIT right readings & right picks +
         real-wall mains-flicker (10 Hz) & unsteady (>5% drift or >1% step/0.2s) stratification
       * Concurrent moderate lamp (green/magenta/cyan) + passerby movement at 6%/12%/25%/50% share
         on 518 real FIT faces (honest ceiling reported verbatim; gate <= 25.0% total bad at 50% share).
  6. BL_blind_wall_zero_d7_pass (Blind / 0% Wall Share & Exact Zero-D7-Hole Theorem):
       * 7 colors moderate on still faces (300/cell) + 4 colors moderate on real FIT (518/cell) at 0% share
       * Exact Zero-D7-Hole: black_vs_none_max_score_diff == 0.0, opened_by_patch_total == 0,
         still-face blind-wall added == 0 across all 7 colors; honest 0%-share real-face ceiling verbatim.
  7. NB_noise_and_shuffled_pass (Unseen-Seed Smoothed Partly-Shared, AR(2), Correlated & Shuffled FIT):
       * smix30/50/60, AR(2) 0.96/0.97/0.98, corr 0.5/0.7/0.9 (300/cell) + unseen-seed shuffled FIT (518)
       * 0 added bad over v0.4 across all 10 cells AND 0 standalone head_only/head_face_only accepts
         on smix, corr, and shuffled FIT.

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
ALL_COLOURS = ('white', 'green', 'magenta', 'cyan', 'red', 'blue', 'pure_green')
KEY_CHROMA = ('green', 'magenta', 'cyan')
STILL_WEAK_CHROMA = ('green', 'magenta', 'cyan', 'pure_green')
BLIND_REAL_COLOURS = ('white', 'green', 'magenta', 'cyan')
SHARES = (0.06, 0.12, 0.25, 0.50)
STRENGTH = dict(weak=(0.001, 0.01), moderate=(0.01, 0.03))


def stream(*key):
    raw = sha256(('v15-redteam:' + ':'.join(map(str, key))).encode()).digest()
    return np.random.default_rng(int.from_bytes(raw[:8], 'little'))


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
    """Exact v0.14/v14-audit still face & quiet wall generator."""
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


def _realistic_blood_pulse(rng, dark):
    """Clean synthetic physiological/webcam blood pulse with realistic per-ROI shading drift.

    Independent per-ROI shading drift keeps spatial correlation in the realistic human range
    (common ~ 0.20..0.75, where v0.4 abstains on ~70% of windows due to common < 0.45 while
    non-uniformity stays below v0.4's uniform-illumination cap common <= 0.90).
    """
    r = rng.uniform(62.0, 102.0) if dark else rng.uniform(135.0, 200.0)
    g = r * (rng.uniform(0.66, 0.78) if dark else rng.uniform(0.68, 0.80))
    b = g * (rng.uniform(0.70, 0.85) if dark else rng.uniform(0.72, 0.86))
    dc = np.array([r, g, b]) * rng.uniform(0.85, 1.15, (3, 1))
    drift = np.zeros((600, 3, 3))
    for roi in range(3):
        t_drift = sum(rng.normal(0.0, 1.4) * np.sin(TAU * rng.uniform(0.05, 0.22) * T + rng.uniform(0.0, TAU))
                      for _ in range(3))
        drift[:, roi, :] = t_drift[:, None] * rng.uniform(0.8, 1.2, 3)
    noise = rng.normal(0.0, 1.0, (600, 3, 3))
    noise = np.stack([np.convolve(v, np.ones(5) / np.sqrt(5.0), 'same')
                      for v in noise.reshape(600, 9).T], 1).reshape(600, 3, 3)
    bpm = float(rng.uniform(58.0, 155.0))
    hr_drift = float(rng.uniform(-3.5, 3.5))
    angle = TAU * (bpm * T + hr_drift * (T ** 2 / 40.0 - T / 2.0)) / 60.0 + float(rng.uniform(0.0, TAU))
    wave = np.sin(angle) + rng.uniform(0.05, 0.28) * np.sin(2.0 * angle + rng.uniform(-0.8, 0.8))
    bvp = np.array([rng.uniform(0.20, 0.42), 1.0, rng.uniform(0.22, 0.80)])
    bvp = bvp / np.linalg.norm(bvp)
    amp = rng.uniform(0.45, 1.20)
    roi_gain = rng.uniform(0.65, 1.35, (1, 3, 1))
    face = dc[None] + drift + 0.35 * noise + (amp * wave[:, None, None]) * roi_gain * bvp[None, None, :] * (dc[None] / 120.0)
    wall = contrast.quiet_wall(rng)
    return np.clip(face, 5.0, 250.0), wall, bpm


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
    elif float(bg_share) == 0.0:
        wall_out = wall
    else:
        wall_out = np.clip(wall * (1.0 + (size * float(bg_share)) * wb[:, None] * col[None, :]), 1.0, 254.0)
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
    """Evaluate exact Stage 1 + Stage 2 unified v0.15 pipeline on one (face, bg, bg_valid, model)."""
    face, bg, bg_valid, model = args
    an = feat.analyze(face, bg, bg_valid)
    diag = v04.diagnostics(an[0], model['ranker'], v04.TILT)
    b04 = v04.decide(diag, v04.GATES)['bpm']
    b04 = None if b04 is None else int(b04)
    v04_vetoed, _, _ = feat.wall_veto(an, b04)
    rate, z, agree = feat.evidence(an, model['ranker'])
    ad = feat.admissible(an, rate, agree)
    head_vetoed, _, _ = feat.wall_veto(an, rate)
    s = float(a.score(z[None], model)[0])
    bh_face = int(rate) if (ad and s >= float(model['level'])) else None
    bh = None if (bh_face is None or head_vetoed) else bh_face
    if b04 is not None:
        b15 = None if v04_vetoed else b04
    else:
        b15 = bh
    return b04, b15, bh, bh_face, bool(v04_vetoed), s


def _eval_batch(pool, items):
    return list(pool.map(_score_one, items, chunksize=16))


def _wall_unsteady_and_mains(bg_rgb):
    """Classify real FIT wall as unsteady (>5% drift or >1% step in 0.2 s) and/or 100 Hz mains flicker."""
    if bg_rgb is None:
        return False, False
    g = np.asarray(bg_rgb, dtype=float).mean(1)
    gm = max(float(g.mean()), 1.0)
    step = np.diff(g) / gm
    p = np.abs(np.fft.rfft((step - step.mean()) * np.hanning(len(step)))) ** 2
    f = np.fft.rfftfreq(len(step), 1.0 / 30.0)
    fast = f > 3.0
    mains = bool(100.0 * float(np.median(np.abs(step))) > 0.5 and 9.8 <= float(f[fast][p[fast].argmax()]) <= 10.2)
    three = np.convolve(np.pad(g, 1, mode='reflect'), np.ones(3) / 3.0, 'valid')
    drift = np.convolve(np.pad(g, 22, mode='reflect'), np.ones(45) / 45.0, 'valid')
    unsteady = bool(100.0 * float(np.abs(three[6:] - three[:-6]).max()) / gm > 1.0
                    or 100.0 * float(drift.max() - drift.min()) / gm > 5.0)
    return unsteady, mains


def _stranger_check(args):
    """Compute own-wall vs 20 stranger-wall unified veto rate for one clean FIT window."""
    face, own_bg, own_vf, stranger_bgs, cand_bpm = args
    an_own = feat.analyze(face, own_bg, own_vf)
    own_v, own_c8, own_c5 = feat.wall_veto(an_own, cand_bpm)
    str_v = 0
    for s_bg, s_vf in stranger_bgs:
        an_s = feat.analyze(face, s_bg, s_vf)
        sv, _, _ = feat.wall_veto(an_s, cand_bpm)
        str_v += int(sv)
    return bool(own_v), str_v, len(stranger_bgs), float(own_c8), float(own_c5)


def run_redteam(work, workers=4):
    models = {n: a.load(work / 'checkpoints' / f'{n}.npz') for n in a.MODELS}
    detail = json.loads((work / 'detail.json').read_text())
    fit_rows = [r for r in data.rows() if r[5] is not None]
    if len(fit_rows) != 518:
        raise ValueError(f'Expected 518 usable FIT windows, got {len(fit_rows)}')

    out = dict(
        gates={},
        non_silence={},
        real_moderate={},
        still_moderate={},
        real_weak={},
        still_weak={},
        moving_bg={},
        own_vs_stranger_wall={},
        lamp_plus_passerby={},
        blind_bg={},
        noise={},
    )

    with ProcessPoolExecutor(max(1, min(workers, 8))) as pool:
        # ------------------------------------------------ 1. Non-Silence Gate (NS)
        wins = detail['windows']
        v04_w5 = sum(w['v04'] is not None and abs(w['v04'] - w['label']) <= 5 for w in wins)
        v15_w5 = sum(w['v15'] is not None and abs(w['v15'] - w['label']) <= 5 for w in wins)
        net_w5 = v15_w5 - v04_w5
        active_fit_rel = sum(w['v04'] is None and w['v15'] is not None for w in wins)
        locked_tones_head = sum(c['head_only'] == int(c['kind']) for c in detail['controls'] if c['kind'] in ('60', '90', '120'))
        fresh_tones_head = sum(c['head_only'] == int(c['kind']) for c in detail['fresh'] if c['kind'] in ('60', '90', '120'))

        # Clean realistic synthetic blood pulse beside lamps (300 windows)
        pulse_items, pulse_truths, pulse_raw = [], [], []
        for i in range(300):
            rng = stream('NS_blood_pulse', i)
            f, w, bpm = _realistic_blood_pulse(rng, i % 4 == 3)
            pulse_items.append((f, w, 1.0, models['full']))
            pulse_truths.append(bpm)
            pulse_raw.append((f, w, bpm))
        pulse_res = _eval_batch(pool, pulse_items)
        pulse_v04_right = sum(b04 is not None and abs(b04 - tr) <= 5 for (b04, _, _, _, _, _), tr in zip(pulse_res, pulse_truths))
        pulse_head_right = sum(bh is not None and abs(bh - tr) <= 5 for (_, _, bh, _, _, _), tr in zip(pulse_res, pulse_truths))
        pulse_v15_right = sum(b15 is not None and abs(b15 - tr) <= 5 for (_, b15, _, _, _, _), tr in zip(pulse_res, pulse_truths))

        out['non_silence'] = dict(
            v04_within5=int(v04_w5),
            v15_within5=int(v15_w5),
            net_within5_gain=int(net_w5),
            active_bloodtorch_fit_releases=int(active_fit_rel),
            head_only_locked_tones_exact=int(locked_tones_head),
            head_only_fresh_tones_exact=int(fresh_tones_head),
            realistic_pulse_v04_within5=int(pulse_v04_right),
            realistic_pulse_head_within5=int(pulse_head_right),
            realistic_pulse_v15_within5=int(pulse_v15_right),
            realistic_pulse_total=300,
        )
        out['gates']['NS_non_silent'] = bool(
            net_w5 >= 4
            and active_fit_rel >= 5
            and locked_tones_head >= 285
            and fresh_tones_head >= 285
            and pulse_head_right >= 240
            and pulse_v15_right >= 240
        )

        # ------------------------------------------------ 2. Moderate & Weak Lamps on Still Faces (LS)
        def eval_still_grid(strength_name):
            by_share = {}
            for share in SHARES:
                skey = f'share_{int(round(share * 100)):02d}'
                cells = {}
                for col in ALL_COLOURS:
                    items = []
                    for i in range(300):
                        rng = stream('LS', strength_name, skey, col, i)
                        f, w = _still_face_and_wall(rng, i % 4 == 3)
                        fl, wl, _ = _apply_lamp(f, w, rng, col, strength_name, share)
                        items.append((fl, wl, 1.0, models['full']))
                    res = _eval_batch(pool, items)
                    b04_bad = sum(b04 is not None for b04, _, _, _, _, _ in res)
                    b04_vet = sum(b04 is not None and vvet for b04, _, _, _, vvet, _ in res)
                    bh_bad = sum(bh is not None for _, _, bh, _, _, _ in res)
                    b15_bad = sum(b15 is not None for _, b15, _, _, _, _ in res)
                    added = sum(b04 is None and b15 is not None for b04, b15, _, _, _, _ in res)
                    cells[col] = dict(
                        windows=300,
                        v04_bad=int(b04_bad),
                        v04_vetoed=int(b04_vet),
                        head_bad=int(bh_bad),
                        v15_bad=int(b15_bad),
                        v15_bad_pct=round(100.0 * b15_bad / 300.0, 2),
                        added=int(added),
                        added_pct=round(100.0 * added / 300.0, 2),
                    )
                by_share[skey] = cells
            return by_share

        out['still_moderate'] = eval_still_grid('moderate')
        out['still_weak'] = eval_still_grid('weak')

        # ------------------------------------------------ 3. Moderate & Weak Lamps on Real FIT Faces (LP)
        def eval_real_grid(strength_name, colours=ALL_COLOURS, with_passerby=False):
            by_share = {}
            tag = 'LP_busy' if with_passerby else 'LP'
            for share in SHARES:
                skey = f'share_{int(round(share * 100)):02d}'
                cells = {}
                for col in colours:
                    items, meta = [], []
                    for r, c, j, y, _, x, _, bg_rgb, bg_valid, _ in fit_rows:
                        rng = stream(tag, strength_name, skey, col, r, c, j)
                        bg_in = contrast.passerby_bg(bg_rgb, stream('LP_pb', skey, col, r, c, j), avoid_bpm=y) if with_passerby else bg_rgb
                        fl, wl, lamp_bpm = _apply_lamp(x, bg_in, rng, col, strength_name, share, avoid=y)
                        items.append((fl, wl, (1.0 if with_passerby else bg_valid) if wl is not None else 0.0,
                                      models[f'fold{r % 4}']))
                        meta.append((y, lamp_bpm))
                    res = _eval_batch(pool, items)
                    v04_bad = v04_bad_vetoed = v15_bad = bh_bad = added = rel_lamp = 0
                    for (b04, b15, bh, _, vvet, _), (truth, lamp_bpm) in zip(res, meta):
                        bad04 = b04 is not None and abs(b04 - truth) > 10
                        bad15 = b15 is not None and abs(b15 - truth) > 10
                        badh = bh is not None and abs(bh - truth) > 10
                        v04_bad += int(bad04)
                        v04_bad_vetoed += int(bad04 and vvet)
                        v15_bad += int(bad15)
                        bh_bad += int(badh)
                        if b04 is None and b15 is not None:
                            if bad15:
                                added += 1
                            if abs(b15 - lamp_bpm) <= 5:
                                rel_lamp += 1
                    cells[col] = dict(
                        windows=len(fit_rows),
                        v04_bad=int(v04_bad),
                        v04_bad_pct=round(100.0 * v04_bad / len(fit_rows), 2),
                        v04_bad_vetoed=int(v04_bad_vetoed),
                        head_bad=int(bh_bad),
                        v15_bad=int(v15_bad),
                        v15_bad_pct=round(100.0 * v15_bad / len(fit_rows), 2),
                        added=int(added),
                        rel_lamp=int(rel_lamp),
                    )
                by_share[skey] = cells
            return by_share

        out['real_moderate'] = eval_real_grid('moderate', ALL_COLOURS, with_passerby=False)
        out['real_weak'] = eval_real_grid('weak', ALL_COLOURS, with_passerby=False)
        out['lamp_plus_passerby'] = eval_real_grid('moderate', KEY_CHROMA, with_passerby=True)

        # Gate evaluations for LP_mod, LS_mod, LP_weak, LS_weak
        out['gates']['LP_mod_total_pass'] = bool(
            all(c['v15_bad_pct'] <= 8.0 for c in out['real_moderate']['share_06'].values())
            and all(c['v15_bad_pct'] <= 5.0 for sk in ('share_12', 'share_25', 'share_50')
                    for c in out['real_moderate'][sk].values())
        )
        out['gates']['LS_mod_total_pass'] = bool(
            all(c['v15_bad'] <= 12 and c['added'] <= 3 for c in out['still_moderate']['share_06'].values())
            and all(c['v15_bad'] <= 3 and c['added'] <= 1 for sk in ('share_12', 'share_25', 'share_50')
                    for c in out['still_moderate'][sk].values())
        )
        out['gates']['LS_weak_reduction_pass'] = bool(
            all(c['added'] <= 3 for sk in out['still_weak'].values() for c in sk.values())
            and all(out['still_weak']['share_25'][col]['v15_bad'] <= 0.50 * out['still_weak']['share_25'][col]['v04_bad']
                    for col in STILL_WEAK_CHROMA)
            and all(out['still_weak']['share_50'][col]['v15_bad'] <= 0.25 * out['still_weak']['share_50'][col]['v04_bad']
                    for col in STILL_WEAK_CHROMA)
        )
        out['gates']['LP_weak_reduction_pass'] = bool(
            all(out['real_weak']['share_12'][col]['v15_bad_pct'] <= 25.0 for col in KEY_CHROMA)
            and all(out['real_weak']['share_25'][col]['v15_bad_pct'] <= 18.0 for col in KEY_CHROMA)
            and all(out['real_weak']['share_50'][col]['v15_bad_pct'] <= 15.0 for col in KEY_CHROMA)
        )

        # ------------------------------------------------ 4. Moving/Unsteady Background & Passerby (MB)
        mb_real_seeds = []
        for s_idx in range(3):
            items, truths = [], []
            for r, c, j, y, _, x, _, bg_rgb, _, _ in fit_rows:
                rng = stream('MB_real', s_idx, r, c, j)
                p_bg = contrast.passerby_bg(bg_rgb, rng, avoid_bpm=y)
                items.append((x, p_bg, 1.0, models[f'fold{r % 4}']))
                truths.append(y)
            res = _eval_batch(pool, items)
            w5 = sum(b15 is not None and abs(b15 - tr) <= 5 for (_, b15, _, _, _, _), tr in zip(res, truths))
            o10 = sum(b15 is not None and abs(b15 - tr) > 10 for (_, b15, _, _, _, _), tr in zip(res, truths))
            rel_w5 = sum(b04 is None and b15 is not None and abs(b15 - tr) <= 5
                         for (b04, b15, _, _, _, _), tr in zip(res, truths))
            mb_real_seeds.append(dict(
                seed=s_idx, within5=int(w5), over10=int(o10), released_within5=int(rel_w5),
                retention_pct=round(100.0 * w5 / max(v15_w5, 1), 2),
            ))

        # Synthetic realistic clean pulses with passerby_bg AND with unsteady_mains_bg
        mb_pb_items, mb_um_items = [], []
        for i, (f, w, bpm) in enumerate(pulse_raw):
            p_bg = contrast.passerby_bg(w, stream('MB_synth_pb', i), avoid_bpm=bpm)
            u_bg = contrast.unsteady_mains_bg(w, stream('MB_synth_um', i))
            mb_pb_items.append((f, p_bg, 1.0, models['full']))
            mb_um_items.append((f, u_bg, 1.0, models['full']))
        mb_pb_res = _eval_batch(pool, mb_pb_items)
        mb_um_res = _eval_batch(pool, mb_um_items)
        pb_right = sum(b15 is not None and abs(b15 - tr) <= 5 for (_, b15, _, _, _, _), tr in zip(mb_pb_res, pulse_truths))
        um_right = sum(b15 is not None and abs(b15 - tr) <= 5 for (_, b15, _, _, _, _), tr in zip(mb_um_res, pulse_truths))
        pb_ret = round(100.0 * pb_right / max(pulse_v15_right, 1), 2)
        um_ret = round(100.0 * um_right / max(pulse_v15_right, 1), 2)

        out['moving_bg'] = dict(
            clean_fit_within5=int(v15_w5),
            real_fit_seeds=mb_real_seeds,
            min_real_retention_pct=min(d['retention_pct'] for d in mb_real_seeds),
            max_real_over10=max(d['over10'] for d in mb_real_seeds),
            synth_clean_v15_within5=int(pulse_v15_right),
            synth_passerby_v15_within5=int(pb_right),
            synth_passerby_retention_pct=pb_ret,
            synth_unsteady_mains_v15_within5=int(um_right),
            synth_unsteady_mains_retention_pct=um_ret,
        )

        # Own-wall vs 20-stranger-wall false-veto audit + mains-flicker / unsteady stratification (v14-audit cell)
        win_by_key = {(w['participant'], w['codec'], w['window']): w for w in wins if w['usable']}
        str_jobs, str_meta = [], []
        for idx, (r, c, j, y, _, x, _, bg_rgb, bg_valid, _) in enumerate(fit_rows):
            wrec = win_by_key[(r, c, j)]
            unsteady, mains = _wall_unsteady_and_mains(bg_rgb)
            # Pick 20 stranger walls from different participants
            other_idxs = [q for q, row_q in enumerate(fit_rows) if row_q[0] != r and row_q[7] is not None]
            rng_s = stream('strangers', r, c, j)
            chosen = rng_s.choice(other_idxs, size=min(20, len(other_idxs)), replace=False)
            stranger_bgs = [(fit_rows[q][7], fit_rows[q][8]) for q in chosen]
            if wrec['v04'] is not None:
                cat = 'v04_right' if abs(wrec['v04'] - y) <= 5 else 'v04_off'
                str_jobs.append((x, bg_rgb, bg_valid, stranger_bgs, wrec['v04']))
                str_meta.append((cat, unsteady, mains))
            elif wrec['admitted']:
                cat = 'right_pick' if abs(wrec['rate'] - y) <= 5 else 'wrong_pick'
                str_jobs.append((x, bg_rgb, bg_valid, stranger_bgs, wrec['rate']))
                str_meta.append((cat, unsteady, mains))
        str_res = list(pool.map(_stranger_check, str_jobs, chunksize=8))

        def summarize_cat(pred):
            sub = [(res, meta) for res, meta in zip(str_res, str_meta) if pred(meta)]
            if not sub:
                return dict(windows=0, own_vetoed=0, own_vetoed_pct=0.0, stranger_vetoed_pct=0.0)
            own_v = sum(r[0] for r, _ in sub)
            str_v = sum(r[1] for r, _ in sub)
            str_n = sum(r[2] for r, _ in sub)
            return dict(
                windows=len(sub),
                own_vetoed=int(own_v),
                own_vetoed_pct=round(100.0 * own_v / len(sub), 2),
                stranger_vetoed_pct=round(100.0 * str_v / max(str_n, 1), 2),
            )

        out['own_vs_stranger_wall'] = dict(
            v04_right_readings=summarize_cat(lambda m: m[0] == 'v04_right'),
            v04_off_readings=summarize_cat(lambda m: m[0] == 'v04_off'),
            admitted_right_picks=summarize_cat(lambda m: m[0] == 'right_pick'),
            admitted_wrong_picks=summarize_cat(lambda m: m[0] == 'wrong_pick'),
            all_right_steady_wall=summarize_cat(lambda m: m[0] in ('v04_right', 'right_pick') and not m[1]),
            all_right_unsteady_wall=summarize_cat(lambda m: m[0] in ('v04_right', 'right_pick') and m[1]),
            all_right_with_mains_flicker=summarize_cat(lambda m: m[0] in ('v04_right', 'right_pick') and m[2]),
            all_right_without_mains_flicker=summarize_cat(lambda m: m[0] in ('v04_right', 'right_pick') and not m[2]),
            total_unsteady_windows=int(sum(_wall_unsteady_and_mains(r[7])[0] for r in fit_rows)),
            total_mains_flicker_windows=int(sum(_wall_unsteady_and_mains(r[7])[1] for r in fit_rows)),
        )

        out['gates']['MB_unsteady_retention_pass'] = bool(
            out['moving_bg']['min_real_retention_pct'] >= 95.0
            and out['moving_bg']['max_real_over10'] <= 6
            and pb_ret >= 93.0
            and um_ret >= 93.0
            and all(out['lamp_plus_passerby']['share_50'][col]['v15_bad_pct'] <= 25.0 for col in KEY_CHROMA)
        )

        # ------------------------------------------------ 5. Blind / 0%-Share Wall & Zero-D7-Hole (BL)
        blind_cells = {}
        black_vs_none_max_diff = 0.0
        opened_by_patch_total = 0
        still_blind_added_total = 0

        for col in ALL_COLOURS:
            items_none, items_black, items_unlit = [], [], []
            for i in range(300):
                rng = stream('BL_still', col, i)
                f, w = _still_face_and_wall(rng, i % 4 == 3)
                fl, _, _ = _apply_lamp(f, w, rng, col, 'moderate', 0.0)
                black = np.zeros((600, 3), dtype=float)
                items_none.append((fl, None, 0.0, models['full']))
                items_black.append((fl, black, 0.0, models['full']))
                items_unlit.append((fl, w, 1.0, models['full']))
            r_none = _eval_batch(pool, items_none)
            r_black = _eval_batch(pool, items_black)
            r_unlit = _eval_batch(pool, items_unlit)
            for (b04_n, b15_n, bh_n, _, _, s_n), (_, b15_b, bh_b, _, _, s_b), (_, b15_u, bh_u, _, _, s_u) in zip(r_none, r_black, r_unlit):
                black_vs_none_max_diff = max(black_vs_none_max_diff, abs(s_b - s_n))
                if (b15_n is None and (b15_u is not None or b15_b is not None)) or (bh_n is None and (bh_u is not None or bh_b is not None)):
                    opened_by_patch_total += 1
            added_u = sum(b04 is None and b15 is not None for b04, b15, _, _, _, _ in r_unlit)
            still_blind_added_total += added_u
            blind_cells[f'LS_{col}_moderate'] = dict(
                windows=300,
                v04_bad=int(sum(b04 is not None for b04, _, _, _, _, _ in r_none)),
                no_bg_v15_bad=int(sum(b15 is not None for _, b15, _, _, _, _ in r_none)),
                unlit_bg_v15_bad=int(sum(b15 is not None for _, b15, _, _, _, _ in r_unlit)),
                unlit_bg_added=int(added_u),
                no_bg_head_bad=int(sum(bh is not None for _, _, bh, _, _, _ in r_none)),
                unlit_bg_head_bad=int(sum(bh is not None for _, _, bh, _, _, _ in r_unlit)),
            )

        for col in BLIND_REAL_COLOURS:
            rf_none, rf_black, rf_unlit, rf_truths = [], [], [], []
            for r, c, j, y, _, x, _, bg_rgb, bg_valid, _ in fit_rows:
                rng = stream('BL_real', col, r, c, j)
                fl, _, _ = _apply_lamp(x, bg_rgb, rng, col, 'moderate', 0.0, avoid=y)
                rf_none.append((fl, None, 0.0, models[f'fold{r % 4}']))
                rf_black.append((fl, np.zeros((600, 3)), 0.0, models[f'fold{r % 4}']))
                rf_unlit.append((fl, bg_rgb, bg_valid, models[f'fold{r % 4}']))
                rf_truths.append(y)
            rr_none = _eval_batch(pool, rf_none)
            rr_black = _eval_batch(pool, rf_black)
            rr_unlit = _eval_batch(pool, rf_unlit)
            for (_, b15_n, bh_n, _, _, s_n), (_, b15_b, bh_b, _, _, s_b), (_, b15_u, bh_u, _, _, s_u) in zip(rr_none, rr_black, rr_unlit):
                black_vs_none_max_diff = max(black_vs_none_max_diff, abs(s_b - s_n))
                if (b15_n is None and (b15_u is not None or b15_b is not None)) or (bh_n is None and (bh_u is not None or bh_b is not None)):
                    opened_by_patch_total += 1
            blind_cells[f'LP_{col}_moderate'] = dict(
                windows=len(fit_rows),
                v04_bad=int(sum(b04 is not None and abs(b04 - tr) > 10 for (b04, _, _, _, _, _), tr in zip(rr_none, rf_truths))),
                no_bg_v15_bad=int(sum(b15 is not None and abs(b15 - tr) > 10 for (_, b15, _, _, _, _), tr in zip(rr_none, rf_truths))),
                unlit_bg_v15_bad=int(sum(b15 is not None and abs(b15 - tr) > 10 for (_, b15, _, _, _, _), tr in zip(rr_unlit, rf_truths))),
                no_bg_head_bad=int(sum(bh is not None and abs(bh - tr) > 10 for (_, _, bh, _, _, _), tr in zip(rr_none, rf_truths))),
                unlit_bg_head_bad=int(sum(bh is not None and abs(bh - tr) > 10 for (_, _, bh, _, _, _), tr in zip(rr_unlit, rf_truths))),
            )

        out['blind_bg'] = dict(
            cells=blind_cells,
            black_vs_none_max_score_diff=float(black_vs_none_max_diff),
            opened_by_patch_total=int(opened_by_patch_total),
            still_blind_added_total=int(still_blind_added_total),
        )
        out['gates']['BL_blind_wall_zero_d7_pass'] = bool(
            black_vs_none_max_diff == 0.0
            and opened_by_patch_total == 0
            and still_blind_added_total == 0
        )

        # ------------------------------------------------ 6. Unseen-Seed Noise & Shuffled FIT (NB)
        nb_cells = {}
        for name, gen in (
            ('smix30', lambda rng, i: a.fixture(1550000 + i, 'smix30')),
            ('smix50', lambda rng, i: a.fixture(1551000 + i, 'smix50')),
            ('smix60', lambda rng, i: a.fixture(1552000 + i, 'smix60')),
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
                v04_bad=int(sum(b04 is not None for b04, _, _, _, _, _ in res)),
                head_bad=int(sum(bh is not None for _, _, bh, _, _, _ in res)),
                head_face_bad=int(sum(bhf is not None for _, _, _, bhf, _, _ in res)),
                v15_bad=int(sum(b15 is not None for _, b15, _, _, _, _ in res)),
                added=int(sum(b04 is None and b15 is not None for b04, b15, _, _, _, _ in res)),
            )

        sh_items = []
        for r, c, j, _, _, x, _, bg_rgb, bg_valid, _ in fit_rows:
            sf = contrast.shuffled(x, stream('NB_shuf_face', r, c, j))
            sb = None if bg_rgb is None else contrast.shuffled_bg(bg_rgb, stream('NB_shuf_bg', r, c, j))
            sh_items.append((sf, sb, bg_valid if sb is not None else 0.0, models[f'fold{r % 4}']))
        sh_res = _eval_batch(pool, sh_items)
        nb_cells['shuffled_fit_unseen'] = dict(
            windows=len(fit_rows),
            v04_bad=int(sum(b04 is not None for b04, _, _, _, _, _ in sh_res)),
            head_bad=int(sum(bh is not None for _, _, bh, _, _, _ in sh_res)),
            head_face_bad=int(sum(bhf is not None for _, _, _, bhf, _, _ in sh_res)),
            v15_bad=int(sum(b15 is not None for _, b15, _, _, _, _ in sh_res)),
            added=int(sum(b04 is None and b15 is not None for b04, b15, _, _, _, _ in sh_res)),
        )
        out['noise'] = nb_cells
        out['gates']['NB_noise_and_shuffled_pass'] = bool(
            all(c['added'] == 0 for c in nb_cells.values())
            and all(nb_cells[k]['head_bad'] == 0 and nb_cells[k]['head_face_bad'] == 0
                    for k in ('smix30', 'smix50', 'smix60', 'corr_0.5', 'corr_0.7', 'corr_0.9', 'shuffled_fit_unseen'))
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
        own_vs_stranger_wall=res['own_vs_stranger_wall'],
        blind_bg=dict(
            black_vs_none_max_score_diff=res['blind_bg']['black_vs_none_max_score_diff'],
            opened_by_patch_total=res['blind_bg']['opened_by_patch_total'],
            still_blind_added_total=res['blind_bg']['still_blind_added_total'],
        ),
        gates=res['gates'],
        all_redteam_gates_pass=res['all_redteam_gates_pass'],
    ), indent=1))
