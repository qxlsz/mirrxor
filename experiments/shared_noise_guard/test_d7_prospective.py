"""Prospective unseen-seed validation & leave-one-condition-out ablations for D7_multi_axis_guard.

Strictly disjoint unseen seed block: 41000..41199 (disjoint from test_guard 2000..2019,
dev exploration 5000..5199, Lock v1 12000..12099, Lock v2 13000..13099, and D6 audit
31000..32099).

Usage:
  python3 -m unittest -v experiments/shared_noise_guard/test_d7_prospective.py
  python3 experiments/shared_noise_guard/test_d7_prospective.py --full-report
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parents[1]))

from experiments.shared_noise_guard import discriminators as dis  # noqa: E402
from experiments.shared_noise_guard import dsp  # noqa: E402
from experiments.shared_noise_guard import run_benchmark as bench  # noqa: E402
from experiments.shared_noise_guard import scenarios as sc  # noqa: E402
from experiments.shared_noise_guard import test_d6_audit as aud  # noqa: E402

PROSPECTIVE_SEEDS = tuple(range(41000, 41200))
ABLATION_SEEDS = tuple(range(41000, 41100))
UNIT_SEEDS = tuple(range(41000, 41030))
N = dsp.N_FRAMES
FS = dsp.FS
TAU = sc.TWO_PI
DC = sc.BASE_RGB


def _prng(tag: str, seed: int) -> random.Random:
    digest = hashlib.sha256(f"d7_prospective:v1:{tag}:{seed}".encode("ascii")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _make_bg_wall(rng: random.Random, lamp_wave_rel=None, bg_gain_range=(0.50, 1.50), sigma: float = 0.22):
    """Simulate a non-skin matte background patch with randomized albedo & illumination gain."""
    wall_dc = (rng.uniform(60.0, 210.0), rng.uniform(60.0, 210.0), rng.uniform(60.0, 210.0))
    slow = sc._slow_drift(rng, 0.06, 0.25)
    slow_amp = rng.uniform(0.001, 0.004)
    g_bg = rng.uniform(*bg_gain_range)
    bg = []
    for c in range(3):
        dc = wall_dc[c]
        if lamp_wave_rel is not None:
            w_ch = lamp_wave_rel[c]
            bg.append([dc * (1.0 + g_bg * w_ch[i] + slow_amp * slow[i]) + rng.gauss(0.0, sigma) for i in range(N)])
        else:
            bg.append([dc * (1.0 + slow_amp * slow[i]) + rng.gauss(0.0, sigma) for i in range(N)])
    return bg


def make_bg_bare_lamp(name: str, colour_fn, strength=(0.008, 0.016)):
    """Bare ambient lamp illuminating both face ROIs and non-skin background patch."""
    def _gen(seed: int):
        rng = _prng(name, seed)
        weights = colour_fn(rng, seed)
        rate = rng.uniform(70.0, 140.0)
        wave = sc._cardiac_wave(rng, rate, rng.uniform(-1.5, 1.5), rng.uniform(0.10, 0.25))
        size = rng.uniform(*strength)
        gains = [rng.uniform(0.85, 1.15) for _ in range(3)]
        rel_face = [[[size * g * w * v for v in wave] for w in weights] for g in gains]
        face = aud.with_noise(rel_face, rng)
        rel_bg = [[size * w * v for v in wave] for w in weights]
        bg = _make_bg_wall(rng, rel_bg)
        return None, face, bg
    return _gen


def make_bg_live_face_lamp(name: str, colour_fn, strength=(0.008, 0.016)):
    """Live moderate-SNR face + ambient lamp illuminating both face and background wall."""
    def _gen(seed: int):
        rng = _prng(name, seed)
        bpm, face = aud.positive("pos_moderate_snr", seed)
        weights = colour_fn(rng, seed)
        rate = rng.uniform(70.0, 140.0)
        while abs(rate - bpm) < 15.0:
            rate = rng.uniform(70.0, 140.0)
        wave = sc._cardiac_wave(rng, rate, rng.uniform(-1.5, 1.5), rng.uniform(0.10, 0.25))
        size = rng.uniform(*strength)
        gains = [rng.uniform(0.85, 1.15) for _ in range(3)]
        rel_face = [[[size * g * w * v for v in wave] for w in weights] for g in gains]
        mixed = [[[v * (1.0 + x) for v, x in zip(face[r][c], rel_face[r][c])] for c in range(3)] for r in range(3)]
        rel_bg = [[size * w * v for v in wave] for w in weights]
        bg = _make_bg_wall(rng, rel_bg)
        return bpm, mixed, bg
    return _gen


def make_bg_clean_face(suite: str):
    """Live face with an unmodulated noisy/drifting background wall."""
    def _gen(seed: int):
        rng = _prng(f"bg_clean_{suite}", seed)
        bpm, face = aud.positive(suite, seed)
        bg = _make_bg_wall(rng, None)
        return bpm, face, bg
    return _gen


def make_sixty_fps_pulse(seed: int, bpm: float = 140.0):
    """20 s @ 60 fps (1200 frames) realistic multi-ROI cardiac pulse with drift & noise."""
    rng = _prng("fps60", seed)
    phi0 = rng.uniform(0.0, TAU)
    phi2 = rng.uniform(-0.5, 0.5)
    drift = rng.uniform(-2.0, 2.0)
    h2 = rng.uniform(0.15, 0.30)
    mod = rng.uniform(0.0035, 0.0060)
    colour = aud.pulse_colour(rng)
    fs60 = 60.0
    n60 = 1200
    wave = []
    for i in range(n60):
        t = i / fs60
        ang = TAU * (bpm * t + drift * (t * t / 40.0 - 0.5 * t)) / 60.0 + phi0
        wave.append(math.sin(ang) + h2 * math.sin(2.0 * ang + phi2))
    cube = []
    for _ in range(3):
        gain = rng.uniform(0.75, 1.25)
        cube.append(
            [[DC[c] * (1.0 + mod * colour[c] * gain * w) + rng.gauss(0.0, 0.25) for w in wave] for c in range(3)]
        )
    return bpm, cube


def make_harmonic_heavy_pulse(seed: int, bpm: float = 70.0):
    """20 s @ 30 fps pulse at 70 BPM with unusually strong 2nd harmonic (0.75x at 140 BPM)."""
    rng = _prng("harm_heavy", seed)
    phi0 = rng.uniform(0.0, TAU)
    phi2 = rng.uniform(-0.4, 0.4)
    mod = rng.uniform(0.0035, 0.0055)
    colour = aud.pulse_colour(rng)
    wave = [math.sin(TAU * bpm / 60.0 * (i / FS) + phi0) + 0.75 * math.sin(2.0 * (TAU * bpm / 60.0 * (i / FS) + phi0) + phi2) for i in range(N)]
    cube = []
    for _ in range(3):
        gain = rng.uniform(0.80, 1.20)
        cube.append(
            [[DC[c] * (1.0 + mod * colour[c] * gain * w) + rng.gauss(0.0, 0.22) for w in wave] for c in range(3)]
        )
    return bpm, cube


def _eval_face_only(make, seeds):
    counts = {k: dict(ok=0, right=0, bad=0) for k in ("D0", "D6_legacy", "D7")}
    reasons_d7 = Counter()
    for s in seeds:
        true, cube = make(s)
        ev = dis.extract_evidence(cube)
        out = dis.evaluate_all(ev)
        mapping = (("D0", out["D0_v04_proxy"]), ("D6_legacy", out["D6_legacy_multi_axis_guard"]), ("D7", out["D7_multi_axis_guard"]))
        reasons_d7[out["D7_multi_axis_guard"].reason] += 1
        for key, dec in mapping:
            if dec.accepted:
                counts[key]["ok"] += 1
                if true is None:
                    counts[key]["bad"] += 1
                else:
                    bpm_val = dec.bpm if dec.bpm is not None else ev.bpm
                    err = abs(bpm_val - true)
                    if err <= 5.0:
                        counts[key]["right"] += 1
                    elif err > 10.0:
                        counts[key]["bad"] += 1
    return counts, reasons_d7


def _eval_with_bg(make_bg, seeds):
    ok_n = right_n = bad_n = 0
    reasons = Counter()
    for s in seeds:
        true, face, bg = make_bg(s)
        ev = dis.extract_evidence(face, bg_rgb=bg)
        dec = dis.evaluate_d7(ev)
        reasons[dec.reason] += 1
        if dec.accepted:
            ok_n += 1
            if true is None:
                bad_n += 1
            else:
                err = abs((dec.bpm or ev.bpm) - true)
                if err <= 5.0:
                    right_n += 1
                elif err > 10.0:
                    bad_n += 1
    return dict(ok=ok_n, right=right_n, bad=bad_n, n=len(seeds)), reasons


def run_ablations(seeds=ABLATION_SEEDS):
    """Leave-one-condition-out ablations proving every added D7 condition carries real weight."""
    rows = []

    def _rate(make, *, bg_mode=False, disable=(), allow_dechirp=True, measure="bad"):
        hits = 0
        for s in seeds:
            if bg_mode:
                true, face, bg = make(s)
                ev = dis.extract_evidence(face, bg_rgb=bg if "bg_none" not in disable else None, allow_dechirp=allow_dechirp)
            else:
                true, face = make(s)
                ev = dis.extract_evidence(face, allow_dechirp=allow_dechirp)
            dec = dis.evaluate_d7(ev, disable=tuple(d for d in disable if d != "bg_none"))
            if measure == "bad":
                if dec.accepted and (true is None or abs((dec.bpm or ev.bpm) - true) > 10.0):
                    hits += 1
            elif measure == "right":
                if dec.accepted and true is not None and abs((dec.bpm or ev.bpm) - true) <= 5.0:
                    hits += 1
        return hits, len(seeds)

    # 1. Background patch vs S0 exact pulse-colored ambient light
    s0_bg = make_bg_bare_lamp("abl_S0", lambda rng, s: aud.pulse_colour(rng), (0.0030, 0.0075))
    rows.append(("BG patch subtraction/veto", "S0 pulse-colored lamp (FA)", *_rate(s0_bg, bg_mode=True), *_rate(s0_bg, bg_mode=True, disable=("bg_none",))))

    # 2. Background patch recovery on S11 live face + green lamp
    s11_bg = make_bg_live_face_lamp("abl_S11", lambda rng, s: aud.tilted(rng, 0.30))
    rows.append(("BG patch HR recovery", "S11 live face + green lamp (Yield5)", *_rate(s11_bg, bg_mode=True, measure="right"), *_rate(s11_bg, bg_mode=True, disable=("bg_none",), measure="right")))

    # 3. Rate-following dechirp vs P9 1.0 BPM/s ramp
    p9 = aud.PULSES["P9 ramp 1.0 BPM/s"]
    rows.append(("Rate-following dechirp", "P9 1.0 BPM/s ramp (Yield5)", *_rate(p9, allow_dechirp=True, measure="right"), *_rate(p9, allow_dechirp=False, measure="right")))

    # 4. Real-face empirical cone vs legacy D6 cos_bvp2 on P2c (115.5 deg)
    p2c = aud.PULSES["P2 colour, CMU Sierra Leone"]
    rows.append(("Empirical real-face cone", "P2c CMU Sierra Leone (Yield5)", *_rate(p2c, measure="right"), *_rate(p2c, disable=("legacy_cos_bvp2",), measure="right")))

    # 5. 2-of-3 ROI occlusion handling vs legacy 3-ROI c_roi on P10
    p10 = aud.PULSES["P10 one region lost"]
    rows.append(("2-of-3 ROI occlusion", "P10 1 dead ROI (Yield5)", *_rate(p10, measure="right"), *_rate(p10, disable=("pair_roi_2of3",), measure="right")))

    # 6. Cross-ROI active-3rd chrominance consistency vs 45-deg scramble (best pair passes c_pair>=0.82, 3rd ROI is 90 deg off)
    scr45 = lambda s: (None, aud.scrambled(s, 45.0))
    rows.append(("Cross-ROI active-3rd chrom", "ROI phase scramble 45 deg (FA)", *_rate(scr45), *_rate(scr45, disable=("roi_rgb_consistency",))))

    # 7. Per-ROI chrominance & 3D RGB consistency vs S5 nod over redder skin
    s5 = aud.SPOOFS["S5 nod over redder skin"]
    rows.append(("Cross-ROI RGB/chrom consist.", "S5 nod over redder skin (FA)", *_rate(s5), *_rate(s5, disable=("roi_rgb_consistency",))))

    # 8. Codec sawtooth crest & harmonic comb vs S8 keyframe pumping
    s8 = aud.SPOOFS["S8 keyframe pumping"]
    rows.append(("Codec sawtooth/comb veto", "S8 keyframe pumping (FA)", *_rate(s8), *_rate(s8, disable=("codec_sawtooth",))))

    # 9. Disjoint 8-seg PLV/ecoh + Hann narrowband ACF vs S10 AR(2) narrowband noise
    s10 = aud.SPOOFS["S10 narrowband noise"]
    rows.append(("Dechirped PLV8+ecoh8+ACF", "S10 AR(2) narrowband noise (FA)", *_rate(s10), *_rate(s10, disable=("temporal_coherence",))))

    # 10. Luminance-SNR-conditioned rho_chrom floor (face-only) vs pulse-strength S1 green lamp
    s1_weak = aud.WEAK_LIGHT["S1 at pulse strength"]
    rows.append(("Luminance-SNR rho_chrom", "WEAK_S1 pulse-strength green (FA)", *_rate(s1_weak), *_rate(s1_weak, disable=("illum_flicker",))))

    # 11. Anti-luminance / dual-oscillator / amplitude envelope (face-only) vs S3 random screen
    s3 = aud.SPOOFS["S3 random screen colours"]
    rows.append(("Screen plausibility envelope", "S3 random screen face-only (FA)", *_rate(s3), *_rate(s3, disable=("screen_envelope",))))

    return rows


class TestD7ProspectiveUnseenSeeds(unittest.TestCase):
    """Prospective gates on strictly unseen seeds 41000..41199."""

    def test_prospective_background_patch_spoofs_zero_fa(self):
        bg_spoofs = {
            "BG_S0_pulse_color": make_bg_bare_lamp("bg_s0", lambda rng, s: aud.pulse_colour(rng), (0.0030, 0.0075)),
            "BG_S1_green": make_bg_bare_lamp("bg_s1", lambda rng, s: aud.tilted(rng, 0.30)),
            "BG_S2_magenta": make_bg_bare_lamp("bg_s2", lambda rng, s: aud.tilted(rng, -0.30)),
            "BG_S3_screen": make_bg_bare_lamp("bg_s3", lambda rng, s: aud.screen(rng)),
            "BG_WEAK_S1": make_bg_bare_lamp("bg_ws1", lambda rng, s: aud.tilted(rng, 0.30), (0.0030, 0.0075)),
            "BG_WEAK_S2": make_bg_bare_lamp("bg_ws2", lambda rng, s: aud.tilted(rng, -0.30), (0.0030, 0.0075)),
            "BG_WEAK_S3": make_bg_bare_lamp("bg_ws3", lambda rng, s: aud.screen(rng), (0.0030, 0.0075)),
        }
        for name, fn in bg_spoofs.items():
            res, _ = _eval_with_bg(fn, UNIT_SEEDS)
            self.assertEqual(res["bad"], 0, f"{name}: {res}")

    def test_prospective_background_patch_live_face_recovery(self):
        rec_cases = {
            "BG_S11_recover": make_bg_live_face_lamp("bg_s11", lambda rng, s: aud.tilted(rng, 0.30)),
            "BG_S12_recover": make_bg_live_face_lamp("bg_s12", lambda rng, s: aud.screen(rng)),
            "BG_S0_face_recover": make_bg_live_face_lamp("bg_s0f", lambda rng, s: aud.pulse_colour(rng), (0.0050, 0.0120)),
        }
        for name, fn in rec_cases.items():
            res, reasons = _eval_with_bg(fn, UNIT_SEEDS)
            self.assertEqual(res["bad"], 0, f"{name} bad readings: {res} {reasons}")
            self.assertGreaterEqual(res["right"] / res["n"], 0.85, f"{name} recovery too low: {res} {reasons}")

    def test_prospective_background_patch_non_degradation(self):
        for suite, floor in (("pos_clean", 0.95), ("pos_moderate_snr", 0.95), ("pos_low_snr", 0.75)):
            res, reasons = _eval_with_bg(make_bg_clean_face(suite), UNIT_SEEDS)
            self.assertEqual(res["bad"], 0, suite)
            self.assertGreaterEqual(res["right"] / res["n"], floor, f"{suite}: {res} {reasons}")

    def test_prospective_face_only_spoofs_and_pulses(self):
        for name in (
            "S1 green light, tilt 30%",
            "S2 magenta light, tilt 30%",
            "S3 random screen colours",
            "S5 nod over redder skin",
            "S8 keyframe pumping",
            "S10 narrowband noise",
            "S11 live face, green light",
            "S12 live face, screen colours",
        ):
            counts, reasons = _eval_face_only(aud.SPOOFS[name], UNIT_SEEDS)
            self.assertLessEqual(counts["D7"]["bad"], 1, f"{name}: {counts['D7']} {reasons}")

        pulse_floors = {
            "P1 colour at 57 deg": 0.90,
            "P2 colour, UBFC-Phys rest": 0.75,
            "P2 colour, CMU India": 0.75,
            "P2 colour, CMU Sierra Leone": 0.75,
            "P3 brightness part, any phase": 0.90,
            "P5 pulse / 5, clean": 0.70,
            "P7 one 2 s movement": 0.80,
            "P8 ramp 0.5 BPM/s": 0.90,
            "P9 ramp 1.0 BPM/s": 0.80,
            "P10 one region lost": 0.85,
            "P11 breathing swing 4 BPM": 0.90,
        }
        for name, floor in pulse_floors.items():
            counts, reasons = _eval_face_only(aud.PULSES[name], UNIT_SEEDS)
            self.assertEqual(counts["D7"]["bad"], 0, f"{name} wrong rate: {counts['D7']}")
            self.assertGreaterEqual(counts["D7"]["right"] / len(UNIT_SEEDS), floor, f"{name}: {counts['D7']} {reasons}")

    def test_prospective_60fps_and_subharmonic_disambiguation(self):
        ok_60 = 0
        for s in UNIT_SEEDS[:20]:
            bpm, cube60 = make_sixty_fps_pulse(s, 140.0)
            # Unstated 60 fps at default fs=30.0 MUST raise ValueError (never alias to 70 BPM)
            with self.assertRaises(ValueError):
                dis.extract_evidence(cube60)
            # Stated fs=60.0 MUST read 140.0 BPM accurately
            ev = dis.extract_evidence(cube60, fs=60.0)
            dec = dis.evaluate_d7(ev)
            if dec.accepted and dec.bpm is not None and abs(dec.bpm - bpm) <= 2.0:
                ok_60 += 1
        self.assertGreaterEqual(ok_60, 19, f"60 fps accurate reads: {ok_60}/20")

        # 2nd-harmonic-heavy 70 BPM pulse must lock to 70 BPM (not double to 140 BPM)
        ok_h = 0
        for s in UNIT_SEEDS[:12]:
            bpm, cube_h = make_harmonic_heavy_pulse(s, 70.0)
            ev = dis.extract_evidence(cube_h)
            dec = dis.evaluate_d7(ev)
            if dec.accepted and dec.bpm is not None and abs(dec.bpm - bpm) <= 2.0:
                ok_h += 1
        self.assertGreaterEqual(ok_h, 11, f"harmonic-heavy 70 BPM reads: {ok_h}/12")

    def test_prospective_leave_one_condition_out_ablations(self):
        rows = run_ablations(UNIT_SEEDS)
        for cond, target, full_hits, n, abl_hits, _ in rows:
            if "(FA)" in target:
                self.assertGreater(
                    abl_hits,
                    full_hits,
                    f"Ablating {cond} did not increase FA on {target}: full={full_hits}/{n}, abl={abl_hits}/{n}",
                )
            else:
                self.assertLess(
                    abl_hits,
                    full_hits,
                    f"Ablating {cond} did not decrease Yield5 on {target}: full={full_hits}/{n}, abl={abl_hits}/{n}",
                )


def run_full_report(out_json: Path | None = None):
    t0 = time.perf_counter()
    report = {"seeds": [PROSPECTIVE_SEEDS[0], PROSPECTIVE_SEEDS[-1]], "face_only_spoofs": {}, "face_only_pulses": {}, "hard_negatives": {}, "bg_patch": {}, "fps60": {}, "ablations": []}

    print("=== 1. Prospective Face-Only Spoofs (200 unseen seeds 41000..41199) ===", flush=True)
    for name, fn in aud.SPOOFS.items():
        counts, reasons = _eval_face_only(fn, PROSPECTIVE_SEEDS)
        report["face_only_spoofs"][name] = {"counts": counts, "top_reasons": dict(reasons.most_common(3))}
        print(
            f"  {name:32s} | D0={counts['D0']['bad']:3d} | D6={counts['D6_legacy']['bad']:3d} | D7={counts['D7']['bad']:3d} / 200",
            flush=True,
        )

    print("\n=== 2. Prospective Hard Negatives & F4 Knobs (200 unseen seeds 41000..41199) ===", flush=True)
    neg_cases = [(g, lambda s, g=g: (None, aud.negative(g, s))) for g in aud.HARD]
    neg_cases.append(("F4_jump_x1.2", lambda s: (None, aud.negative("neg_phase_jump_bvp", s, jump=1.2))))
    neg_cases.append(("F4_step_96deg", lambda s: (None, aud.negative("neg_roi_phase_scrambled", s, step=96.0))))
    for name, fn in neg_cases:
        counts, reasons = _eval_face_only(fn, PROSPECTIVE_SEEDS)
        report["hard_negatives"][name] = {"counts": counts, "top_reasons": dict(reasons.most_common(3))}
        print(
            f"  {name:32s} | D0={counts['D0']['bad']:3d} | D6={counts['D6_legacy']['bad']:3d} | D7={counts['D7']['bad']:3d} / 200",
            flush=True,
        )

    print("\n=== 3. Prospective Stressed Real Pulses (200 unseen seeds 41000..41199) ===", flush=True)
    pulse_cases = [
        ("pos_clean", lambda s: aud.positive("pos_clean", s)),
        ("pos_moderate_snr", lambda s: aud.positive("pos_moderate_snr", s)),
        ("pos_low_snr", lambda s: aud.positive("pos_low_snr", s)),
        ("F1_low_snr_pulse_x0.8", lambda s: aud.positive("pos_low_snr", s, pulse=0.8)),
        ("F2_low_snr_clutter_x1.2", lambda s: aud.positive("pos_low_snr", s, clutter=1.2)),
        ("pos_high_common_starved", lambda s: aud.positive("pos_high_common_starved", s)),
        ("pos_low_common_starved", lambda s: aud.positive("pos_low_common_starved", s)),
        ("P1_57deg", aud.PULSES["P1 colour at 57 deg"]),
        ("P2a_UBFC_rest", aud.PULSES["P2 colour, UBFC-Phys rest"]),
        ("P2b_CMU_India", aud.PULSES["P2 colour, CMU India"]),
        ("P2c_CMU_Sierra_Leone", aud.PULSES["P2 colour, CMU Sierra Leone"]),
        ("P3_grey_any_phase", aud.PULSES["P3 brightness part, any phase"]),
        ("P4_pulse_div3_clean", aud.PULSES["P4 pulse / 3, clean"]),
        ("P5_pulse_div5_clean", aud.PULSES["P5 pulse / 5, clean"]),
        ("P6_uneven_frames", aud.PULSES["P6 uneven frame times"]),
        ("P7_2s_movement", aud.PULSES["P7 one 2 s movement"]),
        ("P8_ramp_0.5_bpms", aud.PULSES["P8 ramp 0.5 BPM/s"]),
        ("P9_ramp_1.0_bpms", aud.PULSES["P9 ramp 1.0 BPM/s"]),
        ("P10_1_region_lost", aud.PULSES["P10 one region lost"]),
        ("P11_breathing_4bpm", aud.PULSES["P11 breathing swing 4 BPM"]),
    ]
    for name, fn in pulse_cases:
        counts, reasons = _eval_face_only(fn, PROSPECTIVE_SEEDS)
        report["face_only_pulses"][name] = {"counts": counts, "top_reasons": dict(reasons.most_common(3))}
        print(
            f"  {name:32s} | D0={counts['D0']['right']:3d} | D6={counts['D6_legacy']['right']:3d} | D7={counts['D7']['right']:3d} (bad={counts['D7']['bad']}) / 200",
            flush=True,
        )

    print("\n=== 4. Prospective Background-Patch Spoofs & Live-Face Recovery (200 unseen seeds) ===", flush=True)
    bg_cases = [
        ("BG_S0_pulse_color_bare", make_bg_bare_lamp("bg_s0", lambda rng, s: aud.pulse_colour(rng), (0.0030, 0.0075))),
        ("BG_S1_green_bare", make_bg_bare_lamp("bg_s1", lambda rng, s: aud.tilted(rng, 0.30))),
        ("BG_S2_magenta_bare", make_bg_bare_lamp("bg_s2", lambda rng, s: aud.tilted(rng, -0.30))),
        ("BG_S3_screen_bare", make_bg_bare_lamp("bg_s3", lambda rng, s: aud.screen(rng))),
        ("BG_WEAK_S1_pulse_str", make_bg_bare_lamp("bg_ws1", lambda rng, s: aud.tilted(rng, 0.30), (0.0030, 0.0075))),
        ("BG_WEAK_S2_pulse_str", make_bg_bare_lamp("bg_ws2", lambda rng, s: aud.tilted(rng, -0.30), (0.0030, 0.0075))),
        ("BG_WEAK_S3_pulse_str", make_bg_bare_lamp("bg_ws3", lambda rng, s: aud.screen(rng), (0.0030, 0.0075))),
        ("BG_S11_live_face_recover", make_bg_live_face_lamp("bg_s11", lambda rng, s: aud.tilted(rng, 0.30))),
        ("BG_S12_live_face_recover", make_bg_live_face_lamp("bg_s12", lambda rng, s: aud.screen(rng))),
        ("BG_S0_live_face_recover", make_bg_live_face_lamp("bg_s0f", lambda rng, s: aud.pulse_colour(rng), (0.0050, 0.0120))),
        ("BG_pos_clean", make_bg_clean_face("pos_clean")),
        ("BG_pos_moderate_snr", make_bg_clean_face("pos_moderate_snr")),
        ("BG_pos_low_snr", make_bg_clean_face("pos_low_snr")),
    ]
    for name, fn in bg_cases:
        res, reasons = _eval_with_bg(fn, PROSPECTIVE_SEEDS)
        report["bg_patch"][name] = {"result": res, "top_reasons": dict(reasons.most_common(3))}
        print(f"  {name:32s} | ok={res['ok']:3d} right={res['right']:3d} bad={res['bad']:3d} / 200 | {dict(reasons.most_common(2))}", flush=True)

    # Honest limit test: face-only glow (bg_gain=0.0 -> wall unilluminated) on S0
    s0_unlit = make_bg_bare_lamp("bg_s0_unlit", lambda rng, s: aud.pulse_colour(rng), (0.0030, 0.0075))
    unlit_bad = 0
    for s in ABLATION_SEEDS:
        _, face, _ = s0_unlit(s)
        bg_only_noise = _make_bg_wall(_prng("unlit_wall", s), None)
        ev = dis.extract_evidence(face, bg_rgb=bg_only_noise)
        if dis.evaluate_d7(ev).accepted:
            unlit_bad += 1
    report["bg_patch"]["HONEST_LIMIT_S0_unlit_bg"] = {"bad": unlit_bad, "n": len(ABLATION_SEEDS)}
    print(f"  {'HONEST_LIMIT_S0_unlit_bg':32s} | bad={unlit_bad:3d} / {len(ABLATION_SEEDS)} (expected high: light misses wall)", flush=True)

    print("\n=== 5. Prospective 60 fps & Subharmonic Disambiguation (100 unseen seeds) ===", flush=True)
    refused_unstated = 0
    accurate_stated = 0
    aliased_stated = 0
    for s in ABLATION_SEEDS:
        bpm, cube60 = make_sixty_fps_pulse(s, 140.0)
        try:
            dec_u = dis.evaluate_d7(dis.extract_evidence(cube60))
            if not dec_u.accepted:
                refused_unstated += 1
        except ValueError:
            refused_unstated += 1
        ev60 = dis.extract_evidence(cube60, fs=60.0)
        dec60 = dis.evaluate_d7(ev60)
        if dec60.accepted and dec60.bpm is not None:
            if abs(dec60.bpm - bpm) <= 2.0:
                accurate_stated += 1
            elif abs(dec60.bpm - 70.0) <= 5.0:
                aliased_stated += 1
    harm_ok = 0
    for s in ABLATION_SEEDS:
        bpm, cube_h = make_harmonic_heavy_pulse(s, 70.0)
        dec_h = dis.evaluate_d7(dis.extract_evidence(cube_h))
        if dec_h.accepted and dec_h.bpm is not None and abs(dec_h.bpm - bpm) <= 2.0:
            harm_ok += 1
    report["fps60"] = dict(
        unstated_60fps_refused=f"{refused_unstated}/100",
        stated_60fps_accurate_140bpm=f"{accurate_stated}/100",
        stated_60fps_aliased_70bpm=f"{aliased_stated}/100",
        harmonic_heavy_70bpm_accurate=f"{harm_ok}/100",
    )
    print(f"  unstated 60fps refused={refused_unstated}/100, stated 60fps accurate={accurate_stated}/100 (aliased={aliased_stated}/100), harm-heavy 70bpm={harm_ok}/100", flush=True)

    print("\n=== 6. Leave-One-Condition-Out Ablations (100 unseen seeds 41000..41099) ===", flush=True)
    abl_rows = run_ablations(ABLATION_SEEDS)
    for cond, target, full_hits, n, abl_hits, _ in abl_rows:
        report["ablations"].append(dict(condition=cond, target=target, full=full_hits, ablated=abl_hits, n=n))
        print(f"  {cond:30s} | {target:36s} | full={full_hits:3d}/{n} -> ablated={abl_hits:3d}/{n}", flush=True)

    elapsed = time.perf_counter() - t0
    rss = bench.peak_rss_mb()
    report["runtime"] = dict(wall_seconds=round(elapsed, 2), peak_rss_mb=round(rss, 2))
    print(f"\nCompleted full prospective + ablation report in {elapsed:.1f} s, peak RSS {rss:.2f} MiB", flush=True)
    if out_json is not None:
        out_json.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    if "--full-report" in sys.argv:
        parser = argparse.ArgumentParser()
        parser.add_argument("--full-report", action="store_true")
        parser.add_argument("--json-out", type=Path, default=None)
        args = parser.parse_args()
        run_full_report(args.json_out)
    else:
        unittest.main()
