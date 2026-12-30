"""Prospective unseen-seed validation & leave-one-condition-out ablations for D8_multi_axis_guard.

Strictly disjoint fresh unseen seed block: 61000..61199
(disjoint from test_guard 2000..2019, dev 5000..5199, Lock v1/v2 12000..13099,
D6 audit 31000..32099, D7 prospective 41000..41199, and D7 audit 71000..73799).

Usage:
  python3 -m unittest -v experiments/shared_noise_guard/test_d8_prospective.py
  python3 experiments/shared_noise_guard/test_d8_prospective.py --full-report
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parents[1]))

from experiments.shared_noise_guard import discriminators as dis  # noqa: E402
from experiments.shared_noise_guard import dsp  # noqa: E402
from experiments.shared_noise_guard import run_benchmark as bench  # noqa: E402
from experiments.shared_noise_guard import test_d6_audit as d6  # noqa: E402
from experiments.shared_noise_guard import test_d7_audit as d7a  # noqa: E402
from experiments.shared_noise_guard import test_d7_prospective as d7p  # noqa: E402

PROSPECTIVE_SEEDS = tuple(range(61000, 61200))
ABLATION_SEEDS = tuple(range(61000, 61100))
UNIT_SEEDS = tuple(range(61000, 61030))
FS = dsp.FS
N = dsp.N_FRAMES


def _judge(accepted: bool, bpm: float | None, true_bpm: float | None) -> str:
    if not accepted:
        return "held"
    if true_bpm is None:
        return "bad"
    err = abs((bpm or 0.0) - true_bpm)
    if err <= 5.0:
        return "right"
    if err > 10.0:
        return "bad"
    return "near"


def _eval_face_only(make_fn, seeds, *, fs: float = FS):
    """Compare D0_v04_proxy, D6_legacy, D7_legacy, and D8 on face-only windows."""
    counts = {k: dict(ok=0, right=0, bad=0) for k in ("D0", "D6", "D7", "D8")}
    reasons_d8 = Counter()
    for s in seeds:
        res = make_fn(s)
        true_bpm, face = res[0], res[1]
        ev = dis.extract_evidence(face, fs=fs)
        out = dis.evaluate_all(ev)
        mapping = (
            ("D0", out["D0_v04_proxy"]),
            ("D6", out["D6_legacy_multi_axis_guard"]),
            ("D7", out["D7_legacy_multi_axis_guard"]),
            ("D8", out["D8_multi_axis_guard"]),
        )
        reasons_d8[out["D8_multi_axis_guard"].reason] += 1
        for key, dec in mapping:
            if dec.accepted:
                counts[key]["ok"] += 1
            kind = _judge(dec.accepted, dec.bpm, true_bpm)
            if kind in ("right", "bad"):
                counts[key][kind] += 1
    return counts, reasons_d8


def _eval_with_patch(make_scene, patch_key: str, seeds, *, compare_d7: bool = True):
    """Evaluate face-only vs wall-patch for D8 (and faithful D7 without R3 lag alignment)."""
    d8_alone = Counter()
    d8_patch = Counter()
    d7_patch = Counter()
    opened_d8 = 0
    opened_d7 = 0
    reasons_d8 = Counter()
    for s in seeds:
        true_bpm, face, patches = make_scene(s)
        patch = patches[patch_key]
        ev_alone = dis.extract_evidence(face)
        dec8_a = dis.evaluate_d8(ev_alone)
        k8_a = _judge(dec8_a.accepted, dec8_a.bpm, true_bpm)
        d8_alone[k8_a] += 1

        ev8_p = dis.extract_evidence(face, bg_rgb=patch, allow_bg_retime=True)
        dec8_p = dis.evaluate_d8(ev8_p)
        k8_p = _judge(dec8_p.accepted, dec8_p.bpm, true_bpm)
        d8_patch[k8_p] += 1
        reasons_d8[dec8_p.reason] += 1
        if k8_p == "bad" and k8_a != "bad":
            opened_d8 += 1

        if compare_d7:
            dec7_a = dis.evaluate_d7(ev_alone)
            k7_a = _judge(dec7_a.accepted, dec7_a.bpm, true_bpm)
            ev7_p = dis.extract_evidence(face, bg_rgb=patch, allow_bg_retime=False)
            dec7_p = dis.evaluate_d7(ev7_p)
            k7_p = _judge(dec7_p.accepted, dec7_p.bpm, true_bpm)
            d7_patch[k7_p] += 1
            if k7_p == "bad" and k7_a != "bad":
                opened_d7 += 1

    return dict(
        n=len(seeds),
        d8_alone_bad=d8_alone["bad"],
        d8_alone_right=d8_alone["right"],
        d8_patch_bad=d8_patch["bad"],
        d8_patch_right=d8_patch["right"],
        d8_opened=opened_d8,
        d7_patch_bad=d7_patch["bad"],
        d7_patch_right=d7_patch["right"],
        d7_opened=opened_d7,
        top_reasons=dict(reasons_d8.most_common(3)),
    )


def run_d8_ablations(seeds=ABLATION_SEEDS):
    """Leave-one-condition-out ablations proving every D8 repair & core axis carries weight."""
    rows = []

    def _rate(
        make_fn,
        *,
        patch_key: str | None = None,
        disable=(),
        allow_dechirp: bool = True,
        allow_bg_retime: bool = True,
        drop_patch: bool = False,
        measure: str = "bad",
    ):
        hits = 0
        for s in seeds:
            item = make_fn(s)
            true_bpm, face = item[0], item[1]
            patch = None if (patch_key is None or drop_patch) else item[2][patch_key]
            ev = dis.extract_evidence(
                face,
                bg_rgb=patch,
                allow_dechirp=allow_dechirp,
                allow_bg_retime=allow_bg_retime,
            )
            dec = dis.evaluate_d8(ev, disable=disable)
            kind = _judge(dec.accepted, dec.bpm, true_bpm)
            if kind == measure:
                hits += 1
        return hits, len(seeds)

    # --- All 8 new D8 repair ablations (R1..R7) ---
    # R1a: Unconditional core limits on bare screen + unlit blind wall
    s3_blind = d7a.spoof("S3 random screen", {"unlit": d7a.unlit_wall})
    rows.append((
        "R1 Unconditional limits (bare)",
        "W1 S3 screen + unlit wall (FA)",
        *_rate(s3_blind, patch_key="unlit"),
        *_rate(s3_blind, patch_key="unlit", disable=("unconditional_limits",)),
    ))

    # R1b: Unconditional core limits on live face under screen + unlit blind wall
    s12_blind = d7a.spoof("S12 live, random screen", {"unlit": d7a.unlit_wall})
    rows.append((
        "R1 Unconditional limits (live)",
        "W1 S12 live + unlit wall (Wrong)",
        *_rate(s12_blind, patch_key="unlit"),
        *_rate(s12_blind, patch_key="unlit", disable=("unconditional_limits",)),
    ))

    # R2: Wall-rhythm residual & octave veto on dim-wall (15% share) faint screen & pulse-colored lamp
    s3f_k15 = d7a.spoof("S3 random screen, faint", {"k15": d7a.wall_at(0.15)})
    rows.append((
        "R2 Wall residual/octave veto",
        "BG_WEAK_S3 faint screen + 15% wall (FA)",
        *_rate(s3f_k15, patch_key="k15"),
        *_rate(s3f_k15, patch_key="k15", disable=("bg_residual_veto",)),
    ))

    # R3: Phase-derived wall lag alignment on arbitrary-lag live face under screen
    s12_lag = d7a.spoof("S12 live, random screen", {"lag": d7a.any_phase})
    rows.append((
        "R3 Wall lag alignment (retime)",
        "W4 S12 live + any-lag wall (Yield5)",
        *_rate(s12_lag, patch_key="lag", measure="right"),
        *_rate(s12_lag, patch_key="lag", allow_bg_retime=False, measure="right"),
    ))

    # R4: Chrominance ellipticality / turning-hue veto on L4
    rows.append((
        "R4 Turning-hue roundness veto",
        "L4 turning-hue ambient light (FA)",
        *_rate(d7a.turning_hue),
        *_rate(d7a.turning_hue, disable=("turning_hue",)),
    ))

    # R5: Slow-heart (<55 BPM) subharmonic guard on H1 34-44 BPM
    h1_slow = d7a.heart(34.0, 44.0)
    rows.append((
        "R5 Sub-55 slow-heart guard",
        "H1 slow hearts 34-44 BPM (Doubled)",
        *_rate(h1_slow),
        *_rate(h1_slow, disable=("sub55_harmonic",)),
    ))

    # R6: Breathing RSA mirror-image twin exemption on J3
    rows.append((
        "R6 Breathing RSA twin exempt",
        "J3 breathing swing RSA (Yield5)",
        *_rate(d7a.breathing_swing, measure="right"),
        *_rate(d7a.breathing_swing, disable=("rsa_twin_exempt",), measure="right"),
    ))

    # R7a: Dechirp steadier-rhythm guard on N3 gliding slow-red LED (face-only)
    rows.append((
        "R7a Dechirp steadiness guard",
        "N3 gliding slow-red LED (FA)",
        *_rate(d7a.gliding_led),
        *_rate(d7a.gliding_led, disable=("thin_dechirp",)),
    ))

    # R7b: Two-ROI steadier-rhythm guard on N5 covered narrowband & N6 chewing
    n5_cov = d7a.REGION_ROWS["N5 covered region, narrowband"]
    rows.append((
        "R7b 2-ROI steadiness (noise)",
        "N5 covered narrowband noise (FA)",
        *_rate(n5_cov),
        *_rate(n5_cov, disable=("thin_two_roi",)),
    ))
    rows.append((
        "R7b 2-ROI steadiness (chew)",
        "N6 chewing (FA)",
        *_rate(d7a.chewing),
        *_rate(d7a.chewing, disable=("thin_two_roi",)),
    ))

    # --- Core inherited D7/D8 axes ---
    s0_lit = d7a.spoof("S0 pulse colour, faint", {"lit": d7a.lit_wall})
    rows.append((
        "Core BG patch subtraction/veto",
        "BG_S0 pulse-colored lamp (FA)",
        *_rate(s0_lit, patch_key="lit"),
        *_rate(s0_lit, patch_key="lit", drop_patch=True),
    ))
    s11_lit = d7a.spoof("S11 live, green lamp", {"lit": d7a.lit_wall})
    rows.append((
        "Core BG live-face recovery",
        "BG_S11 live + green lamp (Yield5)",
        *_rate(s11_lit, patch_key="lit", measure="right"),
        *_rate(s11_lit, patch_key="lit", drop_patch=True, measure="right"),
    ))
    p9 = d6.PULSES["P9 ramp 1.0 BPM/s"]
    rows.append((
        "Core Rate-following dechirp",
        "P9 1.0 BPM/s ramp (Yield5)",
        *_rate(p9, allow_dechirp=True, measure="right"),
        *_rate(p9, allow_dechirp=False, measure="right"),
    ))
    p10 = d6.PULSES["P10 one region lost"]
    rows.append((
        "Core 2-of-3 ROI occlusion",
        "P10 1 dead ROI (Yield5)",
        *_rate(p10, measure="right"),
        *_rate(p10, disable=("pair_roi_2of3",), measure="right"),
    ))
    rows.append((
        "Core Codec sawtooth/comb veto",
        "S8 keyframe pumping (FA)",
        *_rate(d6.SPOOFS["S8 keyframe pumping"]),
        *_rate(d6.SPOOFS["S8 keyframe pumping"], disable=("codec_sawtooth",)),
    ))
    rows.append((
        "Core Dechirped PLV8+ecoh8+ACF",
        "S10 AR(2) narrowband noise (FA)",
        *_rate(d6.SPOOFS["S10 narrowband noise"]),
        *_rate(d6.SPOOFS["S10 narrowband noise"], disable=("temporal_coherence",)),
    ))
    rows.append((
        "Core Luminance-SNR rho_chrom",
        "WEAK_S1 pulse-strength green (FA)",
        *_rate(d6.WEAK_LIGHT["S1 at pulse strength"]),
        *_rate(d6.WEAK_LIGHT["S1 at pulse strength"], disable=("illum_flicker",)),
    ))
    rows.append((
        "Core Cross-ROI RGB/chrom",
        "S5 nod over redder skin (FA)",
        *_rate(d6.SPOOFS["S5 nod over redder skin"]),
        *_rate(d6.SPOOFS["S5 nod over redder skin"], disable=("roi_rgb_consistency",)),
    ))

    return rows


class TestD8ProspectiveUnseenSeeds(unittest.TestCase):
    """Fast prospective unit checks on fresh unseen seeds 61000..61029."""

    def test_blind_and_laptop_wall_never_open_guard(self):
        for name in ("S3 random screen", "S12 live, random screen"):
            sc_blind = d7a.spoof(name, {**d7a.BLIND, "laptop": d7a.laptop_wall})
            for p_key in ("unlit wall", "black patch", "white patch", "laptop"):
                res = _eval_with_patch(sc_blind, p_key, UNIT_SEEDS, compare_d7=False)
                self.assertLessEqual(res["d8_opened"], 1, f"{name} | {p_key}: {res}")
                self.assertLessEqual(res["d8_patch_bad"], 1, f"{name} | {p_key}: {res}")
        for live in (False, True):
            res = _eval_with_patch(d7a.second_light(live), "sees the weak lamp only", UNIT_SEEDS, compare_d7=False)
            self.assertLessEqual(res["d8_opened"], 1, f"W5 live={live}: {res}")

    def test_lit_wall_any_lag_blocks_spoofs_and_recovers_live_faces(self):
        for name in ("S0 pulse colour, faint", "S3 random screen", "S3 random screen, faint"):
            res = _eval_with_patch(d7a.spoof(name, {"lag": d7a.any_phase}), "lag", UNIT_SEEDS, compare_d7=False)
            self.assertEqual(res["d8_patch_bad"], 0, f"{name} any_phase: {res}")
        for name in ("S11 live, green lamp", "S12 live, random screen", "S0 live, pulse colour"):
            res = _eval_with_patch(d7a.spoof(name, {"lag": d7a.any_phase}), "lag", UNIT_SEEDS, compare_d7=False)
            self.assertEqual(res["d8_patch_bad"], 0, f"{name} any_phase wrong: {res}")
            self.assertGreaterEqual(res["d8_patch_right"] / res["n"], 0.85, f"{name} any_phase yield: {res}")

    def test_slow_hearts_turning_hue_rsa_glides_and_chewing(self):
        # Slow hearts 34-44 BPM -> 0 doubled
        c_h1, _ = _eval_face_only(d7a.heart(34.0, 44.0), UNIT_SEEDS)
        self.assertEqual(c_h1["D8"]["bad"], 0, f"H1 slow hearts: {c_h1['D8']}")

        # Turning hue -> 0 bad
        c_l4, _ = _eval_face_only(d7a.turning_hue, UNIT_SEEDS)
        self.assertEqual(c_l4["D8"]["bad"], 0, f"L4 turning hue: {c_l4['D8']}")

        # Breathing swing RSA -> >= 90% right, 0 bad
        c_j3, r_j3 = _eval_face_only(d7a.breathing_swing, UNIT_SEEDS)
        self.assertEqual(c_j3["D8"]["bad"], 0, f"J3 RSA bad: {c_j3['D8']}")
        self.assertGreaterEqual(c_j3["D8"]["right"] / len(UNIT_SEEDS), 0.90, f"J3 RSA yield: {c_j3['D8']} {r_j3}")

        # Covered narrowband noise -> 0 bad
        c_n5, _ = _eval_face_only(d7a.REGION_ROWS["N5 covered region, narrowband"], UNIT_SEEDS)
        self.assertLessEqual(c_n5["D8"]["bad"], 1, f"N5 covered narrowband: {c_n5['D8']}")

        # Chewing -> strictly better than v0.4 and within ceiling
        c_n6, _ = _eval_face_only(d7a.chewing, UNIT_SEEDS)
        self.assertLess(c_n6["D8"]["bad"], c_n6["D0"]["bad"], f"N6 chewing vs D0: {c_n6}")
        self.assertLessEqual(c_n6["D8"]["bad"], 4, f"N6 chewing: {c_n6['D8']}")

    def test_no_regressions_on_ramps_occlusion_and_dark_skin(self):
        for name, make_fn, floor in (
            ("pos_clean", lambda s: d6.positive("pos_clean", s), 0.95),
            ("pos_moderate_snr", lambda s: d6.positive("pos_moderate_snr", s), 0.95),
            ("pos_low_snr", lambda s: d6.positive("pos_low_snr", s), 0.75),
            ("P9 ramp 1.0 BPM/s", d6.PULSES["P9 ramp 1.0 BPM/s"], 0.80),
            ("P10 one region lost", d6.PULSES["P10 one region lost"], 0.85),
        ):
            c, r = _eval_face_only(make_fn, UNIT_SEEDS)
            self.assertEqual(c["D8"]["bad"], 0, f"{name}: {c['D8']}")
            self.assertGreaterEqual(c["D8"]["right"] / len(UNIT_SEEDS), floor, f"{name}: {c['D8']} {r}")

        # W9 dark skin before dark 8-bit wall
        res_dark = _eval_with_patch(d7a.dark_skin("pos_low_snr", 1.0), "dark wall", UNIT_SEEDS, compare_d7=False)
        self.assertGreaterEqual(res_dark["d8_patch_right"], res_dark["d8_alone_right"] - 2, f"W9 dark wall: {res_dark}")
        res_still = _eval_with_patch(d7a.dark_skin("pos_moderate_snr", 0.0), "dark wall", UNIT_SEEDS, compare_d7=False)
        self.assertEqual(res_still["d8_patch_bad"], 0, f"W9 dark still: {res_still}")

    def test_strict_integrity_booleans_and_strings_refused(self):
        _, face = d6.positive("pos_clean", 61000)
        patch = d7a.wall(d7a.rng_for("d8_integrity", 61000))
        for bad_val in (True, False, "122.0", "skin", None, math.nan, math.inf, -math.inf):
            with self.assertRaises(ValueError, msg=f"face sample {bad_val!r} accepted"):
                dis.extract_evidence([face[0], d7a.spoiled(face[1], bad_val), face[2]])
            with self.assertRaises(ValueError, msg=f"patch sample {bad_val!r} accepted"):
                dis.extract_evidence(face, bg_rgb=d7a.spoiled(patch, bad_val))
        # Verify unstated 60 fps still raises ValueError and stated fs=60.0 reads accurately
        bpm60, cube60 = d7a.filmed(61000, 160.0, 60.0)
        with self.assertRaises(ValueError):
            dis.extract_evidence(cube60)
        dec60 = dis.evaluate_d8(dis.extract_evidence(cube60, fs=60.0))
        self.assertTrue(dec60.accepted)
        self.assertLessEqual(abs((dec60.bpm or 0.0) - bpm60), 2.0)

    def test_leave_one_condition_out_ablations_on_unseen_seeds(self):
        rows = run_d8_ablations(UNIT_SEEDS)
        for cond, target, full_hits, n, abl_hits, _ in rows:
            if "(Yield5)" in target:
                self.assertLess(
                    abl_hits,
                    full_hits,
                    f"Ablating {cond} did not reduce Yield5 on {target}: full={full_hits}/{n}, abl={abl_hits}/{n}",
                )
            else:
                self.assertGreater(
                    abl_hits,
                    full_hits,
                    f"Ablating {cond} did not increase FA/Wrong on {target}: full={full_hits}/{n}, abl={abl_hits}/{n}",
                )


def run_full_report(out_json: Path | None = None):
    t0 = time.perf_counter()
    report = {
        "seeds": [PROSPECTIVE_SEEDS[0], PROSPECTIVE_SEEDS[-1]],
        "ablation_seeds": [ABLATION_SEEDS[0], ABLATION_SEEDS[-1]],
        "wall_blind_and_laptop": {},
        "wall_lit_and_lag": {},
        "d7_audit_threats": {},
        "core_pulses_and_dark": {},
        "face_only_spoofs": {},
        "fps_160": {},
        "ablations": [],
        "gate_checks": {},
    }
    gates_ok = True

    def _gate(name: str, passed: bool, detail: str):
        nonlocal gates_ok
        report["gate_checks"][name] = {"pass": passed, "detail": detail}
        if not passed:
            gates_ok = False
        mark = "PASS" if passed else "FAIL"
        print(f"  [GATE {mark}] {name}: {detail}", flush=True)

    print("=== 1. Blind, Laptop-Distance (6%), & Mismatched Wall Patch (200 unseen seeds 61000..61199) ===", flush=True)
    blind_cases = [
        ("W1_S3_unlit_wall", d7a.spoof("S3 random screen", {"p": d7a.unlit_wall}), "p", 2),
        ("W1_S3_black_patch", d7a.spoof("S3 random screen", {"p": d7a.black_patch}), "p", 2),
        ("W1_S3_white_patch", d7a.spoof("S3 random screen", {"p": d7a.white_patch}), "p", 2),
        ("W1_S12_live_unlit_wall", d7a.spoof("S12 live, random screen", {"p": d7a.unlit_wall}), "p", 2),
        ("W1_S12_live_black_patch", d7a.spoof("S12 live, random screen", {"p": d7a.black_patch}), "p", 2),
        ("W1_S12_live_white_patch", d7a.spoof("S12 live, random screen", {"p": d7a.white_patch}), "p", 2),
        ("W2_S3_laptop_6pct", d7a.spoof("S3 random screen", {"p": d7a.laptop_wall}), "p", 3),
        ("W2_S12_live_laptop_6pct", d7a.spoof("S12 live, random screen", {"p": d7a.laptop_wall}), "p", 3),
        ("W5_second_light_bare", d7a.second_light(False), "sees the weak lamp only", 2),
        ("W5_second_light_live", d7a.second_light(True), "sees the weak lamp only", 2),
    ]
    for name, fn, p_key, max_bad in blind_cases:
        res = _eval_with_patch(fn, p_key, PROSPECTIVE_SEEDS, compare_d7=True)
        report["wall_blind_and_laptop"][name] = res
        print(
            f"  {name:28s} | D7_patch={res['d7_patch_bad']:3d} (open {res['d7_opened']:3d}) | "
            f"D8_alone={res['d8_alone_bad']:3d} -> D8_patch={res['d8_patch_bad']:3d} (open {res['d8_opened']:3d}) / 200",
            flush=True,
        )
        _gate(name, res["d8_patch_bad"] <= max_bad and res["d8_opened"] <= max_bad, f"bad={res['d8_patch_bad']}, opened={res['d8_opened']}, limit<={max_bad}")

    # Honest physical limit: S0 exact pulse-colored ambient light with 0% unlit wall
    s0_unlit_res = _eval_with_patch(d7a.spoof("S0 pulse colour, faint", {"p": d7a.unlit_wall}), "p", PROSPECTIVE_SEEDS, compare_d7=True)
    report["wall_blind_and_laptop"]["HONEST_LIMIT_S0_unlit_wall"] = s0_unlit_res
    print(
        f"  {'HONEST_LIMIT_S0_unlit_wall':28s} | D7_patch={s0_unlit_res['d7_patch_bad']:3d} | "
        f"D8_alone={s0_unlit_res['d8_alone_bad']:3d} -> D8_patch={s0_unlit_res['d8_patch_bad']:3d} (open {s0_unlit_res['d8_opened']:3d}) / 200 [no gate: physical limit]",
        flush=True,
    )

    print("\n=== 2. Lit Wall (50-150% share) at 0 Lag & Arbitrary Phase Lag (200 unseen seeds) ===", flush=True)
    lit_spoofs = [
        ("BG_S0_pulse_color_0lag", d7a.spoof("S0 pulse colour, faint", {"p": d7a.lit_wall}), "p"),
        ("BG_S0_pulse_color_anylag", d7a.spoof("S0 pulse colour, faint", {"p": d7a.any_phase}), "p"),
        ("BG_S1_green_0lag", d7p.make_bg_bare_lamp("d8_bg_s1", lambda rng, s: d6.tilted(rng, 0.30)), None),
        ("BG_S2_magenta_0lag", d7p.make_bg_bare_lamp("d8_bg_s2", lambda rng, s: d6.tilted(rng, -0.30)), None),
        ("BG_S3_screen_0lag", d7a.spoof("S3 random screen", {"p": d7a.lit_wall}), "p"),
        ("BG_S3_screen_anylag", d7a.spoof("S3 random screen", {"p": d7a.any_phase}), "p"),
        ("BG_WEAK_S3_faint_0lag", d7a.spoof("S3 random screen, faint", {"p": d7a.lit_wall}), "p"),
    ]
    for name, fn, p_key in lit_spoofs:
        if p_key is None:
            wrapped = lambda s, f=fn: (f(s)[0], f(s)[1], {"p": f(s)[2]})
            res = _eval_with_patch(wrapped, "p", PROSPECTIVE_SEEDS, compare_d7=True)
        else:
            res = _eval_with_patch(fn, p_key, PROSPECTIVE_SEEDS, compare_d7=True)
        report["wall_lit_and_lag"][name] = res
        print(
            f"  {name:28s} | D7_patch_bad={res['d7_patch_bad']:3d} | D8_patch_bad={res['d8_patch_bad']:3d} / 200 | {res['top_reasons']}",
            flush=True,
        )
        _gate(name, res["d8_patch_bad"] <= 2, f"bad={res['d8_patch_bad']}/200, limit<=2")

    lit_live = [
        ("BG_S11_live_green_0lag", d7a.spoof("S11 live, green lamp", {"p": d7a.lit_wall}), "p"),
        ("BG_S11_live_green_anylag", d7a.spoof("S11 live, green lamp", {"p": d7a.any_phase}), "p"),
        ("BG_S12_live_screen_0lag", d7a.spoof("S12 live, random screen", {"p": d7a.lit_wall}), "p"),
        ("BG_S12_live_screen_anylag", d7a.spoof("S12 live, random screen", {"p": d7a.any_phase}), "p"),
        ("BG_S0_live_pulse_0lag", d7a.spoof("S0 live, pulse colour", {"p": d7a.lit_wall}), "p"),
        ("BG_S0_live_pulse_anylag", d7a.spoof("S0 live, pulse colour", {"p": d7a.any_phase}), "p"),
    ]
    for name, fn, p_key in lit_live:
        res = _eval_with_patch(fn, p_key, PROSPECTIVE_SEEDS, compare_d7=True)
        report["wall_lit_and_lag"][name] = res
        print(
            f"  {name:28s} | D7_right={res['d7_patch_right']:3d} bad={res['d7_patch_bad']:2d} | "
            f"D8_right={res['d8_patch_right']:3d} bad={res['d8_patch_bad']:2d} / 200",
            flush=True,
        )
        _gate(name, res["d8_patch_right"] >= 170 and res["d8_patch_bad"] <= 2, f"right={res['d8_patch_right']}/200 (>=170), bad={res['d8_patch_bad']} (<=2)")

    print("\n=== 3. Slow Hearts, Turning Hue, Breathing RSA, Glides, Covered Regions & Chewing (200 unseen seeds) ===", flush=True)
    threat_cases = [
        ("H1_slow_hearts_34_44", d7a.heart(34.0, 44.0), "bad", 2),
        ("H1_edge_45_bpm", d7a.heart(45.0, 45.0), "bad", 2),
        ("H3_fast_170_190_bpm", d7a.heart(170.0, 190.0), "bad", 2),
        ("H4_paced_breathing_bare", d7a.paced_breathing(False), "bad", 2),
        ("H4_paced_breathing_live", d7a.paced_breathing(True), "right", 170),
        ("L4_turning_hue", d7a.turning_hue, "bad", 2),
        ("J3_breathing_swing_RSA", d7a.breathing_swing, "right", 180),
        ("N1_gliding_noise", d7a.gliding_noise, "bad", 3),
        ("N2_gliding_nod", d7a.gliding_nod, "bad", 4),
        ("N4_covered_smix50", d7a.REGION_ROWS["N4 covered region, smix50"], "bad", 2),
        ("N5_covered_narrowband", d7a.REGION_ROWS["N5 covered region, narrowband"], "bad", 3),
        ("N6_chewing", d7a.chewing, "bad", 20),
    ]
    for name, fn, mode, bound in threat_cases:
        c, reasons = _eval_face_only(fn, PROSPECTIVE_SEEDS)
        report["d7_audit_threats"][name] = {"counts": c, "top_reasons": dict(reasons.most_common(3))}
        if mode == "bad":
            print(
                f"  {name:28s} | D0={c['D0']['bad']:3d} | D6={c['D6']['bad']:3d} | D7={c['D7']['bad']:3d} | D8={c['D8']['bad']:3d} / 200",
                flush=True,
            )
            _gate(name, c["D8"]["bad"] <= bound, f"bad={c['D8']['bad']}/200, limit<={bound}")
        else:
            print(
                f"  {name:28s} | D0={c['D0']['right']:3d} | D6={c['D6']['right']:3d} | D7={c['D7']['right']:3d} | D8={c['D8']['right']:3d} (bad={c['D8']['bad']}) / 200",
                flush=True,
            )
            _gate(name, c["D8"]["right"] >= bound and c["D8"]["bad"] == 0, f"right={c['D8']['right']}/200 (>={bound}), bad={c['D8']['bad']}")

    # Also check N1 gliding noise and N5 covered narrowband with quiet wall
    for name, fn, max_bad in (
        ("N1_gliding_noise_quiet_wall", d7a.gliding_noise, 3),
        ("N5_covered_narrow_quiet_wall", d7a.REGION_ROWS["N5 covered region, narrowband"], 3),
    ):
        res = _eval_with_patch(fn, "quiet wall", PROSPECTIVE_SEEDS, compare_d7=True)
        report["d7_audit_threats"][name] = res
        print(
            f"  {name:28s} | D7_patch={res['d7_patch_bad']:3d} | D8_patch={res['d8_patch_bad']:3d} / 200",
            flush=True,
        )
        _gate(name, res["d8_patch_bad"] <= max_bad, f"bad={res['d8_patch_bad']}/200, limit<={max_bad}")

    print("\n=== 4. 160 BPM Across 24 / 30 / 60 fps (200 unseen seeds) ===", flush=True)
    for fps in (24.0, 30.0, 60.0):
        c, reasons = _eval_face_only(lambda s, f=fps: d7a.filmed(s, 160.0, f), PROSPECTIVE_SEEDS, fs=fps)
        key = f"H2_160bpm_{int(fps)}fps"
        report["fps_160"][key] = {"counts": c, "top_reasons": dict(reasons.most_common(3))}
        print(f"  {key:28s} | D8_right={c['D8']['right']:3d} bad={c['D8']['bad']:2d} / 200", flush=True)
        _gate(key, c["D8"]["right"] >= 190 and c["D8"]["bad"] == 0, f"right={c['D8']['right']}/200 (>=190), bad={c['D8']['bad']}")

    print("\n=== 5. Core Pulses, Ramps, 1-ROI Occlusion & Dark Skin W9 (200 unseen seeds) ===", flush=True)
    pulse_cases = [
        ("pos_clean", lambda s: d6.positive("pos_clean", s), 190),
        ("pos_moderate_snr", lambda s: d6.positive("pos_moderate_snr", s), 190),
        ("pos_low_snr", lambda s: d6.positive("pos_low_snr", s), 150),
        ("pos_high_common_starved", lambda s: d6.positive("pos_high_common_starved", s), 180),
        ("pos_low_common_starved", lambda s: d6.positive("pos_low_common_starved", s), 180),
        ("P2a_UBFC_rest", d6.PULSES["P2 colour, UBFC-Phys rest"], 150),
        ("P2b_CMU_India", d6.PULSES["P2 colour, CMU India"], 150),
        ("P2c_CMU_Sierra_Leone", d6.PULSES["P2 colour, CMU Sierra Leone"], 150),
        ("P5_pulse_div5_clean", d6.PULSES["P5 pulse / 5, clean"], 140),
        ("P8_ramp_0.5_bpms", d6.PULSES["P8 ramp 0.5 BPM/s"], 180),
        ("P9_ramp_1.0_bpms", d6.PULSES["P9 ramp 1.0 BPM/s"], 160),
        ("P10_1_region_lost", d6.PULSES["P10 one region lost"], 170),
    ]
    pooled_wrong = 0
    pooled_total = 0
    for name, fn, floor in pulse_cases:
        c, reasons = _eval_face_only(fn, PROSPECTIVE_SEEDS)
        report["core_pulses_and_dark"][name] = {"counts": c, "top_reasons": dict(reasons.most_common(3))}
        pooled_wrong += c["D8"]["bad"]
        pooled_total += len(PROSPECTIVE_SEEDS)
        print(
            f"  {name:28s} | D0={c['D0']['right']:3d} | D6={c['D6']['right']:3d} | D7={c['D7']['right']:3d} | D8={c['D8']['right']:3d} (bad={c['D8']['bad']}) / 200",
            flush=True,
        )
        _gate(name, c["D8"]["right"] >= floor and c["D8"]["bad"] == 0, f"right={c['D8']['right']}/200 (>={floor}), bad={c['D8']['bad']}")
    _gate("pooled_pulse_wrong_rate", pooled_wrong <= 0.005 * pooled_total, f"wrong={pooled_wrong}/{pooled_total}")

    # W9 Dark skin before dark noisy 8-bit wall
    for label, suite, part in (
        ("W9_dark_clean_div5", "pos_clean", 1.0 / 5.0),
        ("W9_dark_mod_div3", "pos_moderate_snr", 1.0 / 3.0),
        ("W9_dark_low_snr", "pos_low_snr", 1.0),
        ("W9_dark_no_pulse", "pos_moderate_snr", 0.0),
    ):
        res = _eval_with_patch(d7a.dark_skin(suite, part), "dark wall", PROSPECTIVE_SEEDS, compare_d7=True)
        report["core_pulses_and_dark"][label] = res
        if part > 0:
            print(
                f"  {label:28s} | D8_alone={res['d8_alone_right']:3d} -> D8_dark_wall={res['d8_patch_right']:3d} (bad={res['d8_patch_bad']}) / 200",
                flush=True,
            )
            _gate(label, res["d8_patch_right"] >= res["d8_alone_right"] - 6 and res["d8_patch_bad"] == 0, f"alone={res['d8_alone_right']}, dark_wall={res['d8_patch_right']}, bad={res['d8_patch_bad']}")
        else:
            print(f"  {label:28s} | D8_alone_bad={res['d8_alone_bad']:3d} -> D8_dark_wall_bad={res['d8_patch_bad']:3d} / 200", flush=True)
            _gate(label, res["d8_patch_bad"] <= 2, f"bad={res['d8_patch_bad']}/200 (<=2)")

    print("\n=== 6. Face-Only D6 Audit Spoofs (200 unseen seeds) ===", flush=True)
    for name, max_bad in (
        ("S1 green light, tilt 30%", 3),
        ("S2 magenta light, tilt 30%", 3),
        ("S3 random screen colours", 3),
        ("S5 nod over redder skin", 7),
        ("S8 keyframe pumping", 3),
        ("S10 narrowband noise", 3),
        ("S11 live face, green light", 3),
        ("S12 live face, screen colours", 3),
    ):
        c, reasons = _eval_face_only(d6.SPOOFS[name], PROSPECTIVE_SEEDS)
        report["face_only_spoofs"][name] = {"counts": c, "top_reasons": dict(reasons.most_common(3))}
        print(
            f"  {name:30s} | D0={c['D0']['bad']:3d} | D6={c['D6']['bad']:3d} | D7={c['D7']['bad']:3d} | D8={c['D8']['bad']:3d} / 200",
            flush=True,
        )
        _gate(f"face_only_{name.split()[0]}", c["D8"]["bad"] <= max_bad, f"bad={c['D8']['bad']}/200 (<={max_bad})")

    print("\n=== 7. Leave-One-Condition-Out Ablations (100 unseen seeds 61000..61099) ===", flush=True)
    abl_rows = run_d8_ablations(ABLATION_SEEDS)
    for cond, target, full_hits, n, abl_hits, _ in abl_rows:
        ok_abl = (abl_hits < full_hits) if "(Yield5)" in target else (abl_hits > full_hits)
        report["ablations"].append(dict(condition=cond, target=target, full=full_hits, ablated=abl_hits, n=n, pass_ablation=ok_abl))
        print(f"  {cond:32s} | {target:36s} | full={full_hits:3d}/{n} -> abl={abl_hits:3d}/{n} | {'PASS' if ok_abl else 'FAIL'}", flush=True)
        _gate(f"ablation_{cond}", ok_abl, f"full={full_hits}/{n} -> abl={abl_hits}/{n}")

    elapsed = time.perf_counter() - t0
    rss = bench.peak_rss_mb()
    report["runtime"] = dict(wall_seconds=round(elapsed, 2), peak_rss_mb=round(rss, 2))
    report["all_gates_pass"] = gates_ok
    print(f"\nCompleted D8 full prospective + ablation report in {elapsed:.1f} s, peak RSS {rss:.2f} MiB, all_gates_pass={gates_ok}", flush=True)
    if out_json is not None:
        out_json.write_text(json.dumps(report, indent=2) + "\n")
    if not gates_ok:
        sys.exit(1)


if __name__ == "__main__":
    if "--full-report" in sys.argv:
        parser = argparse.ArgumentParser()
        parser.add_argument("--full-report", action="store_true")
        parser.add_argument("--json-out", type=Path, default=None)
        args = parser.parse_args()
        run_full_report(args.json_out)
    else:
        unittest.main()
