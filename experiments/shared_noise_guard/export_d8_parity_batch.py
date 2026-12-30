"""Stream deterministic D8 cross-language parity vectors + Python b140bf8 reference outputs to JSONL.

Strictly file-based ($TMPDIR JSONL) exchange — zero interactive stdio pipes, low peak RSS (< 60 MiB).
Generates >= 330 canonical deterministic vectors spanning ALL D6 & D7 audit attacks:
  - W1/W2/W5 blind (0%), laptop-distance (~6%), and mismatched wall patches (bare & live)
  - W3/W4/W6/W7/W8/W9 illuminated walls (0 lag, row lag, arbitrary lag, tinted, multi-patch, dark wall)
  - H1 slow hearts (34-44 & 45 BPM), H2 160 BPM @ 24/30/60 fps, H3 170-190 BPM, H4 paced breathing
  - L4 turning-hue ambient light, L5 screen at double rate, J1/J2/J3 breathing RSA
  - N1..N6 glides, covered regions, and chewing
  - All D6 audit spoofs (S0..S13), all 9 HARD negatives + F4 shifts, weak ambient light, P0..P11 pulses
  - Resampling (24/25/45/60 fps), ablation flags, flat/clipped traces, and invalid NaN/Inf/bool/str inputs

Usage:
  python3 experiments/shared_noise_guard/export_d8_parity_batch.py --out-dir "$TMPDIR"
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, Iterator, List, Sequence, Tuple

HERE = Path(__file__).resolve().parent
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parents[1]))

from experiments.shared_noise_guard import discriminators as dis  # noqa: E402
from experiments.shared_noise_guard import test_d6_audit as d6  # noqa: E402
from experiments.shared_noise_guard import test_d7_audit as d7a  # noqa: E402
from experiments.shared_noise_guard import test_d7_prospective as d7p  # noqa: E402

SCALAR_FIELDS: Tuple[str, ...] = (
    "bpm",
    "amp",
    "d7_bpm",
    "d7_slope_bpm_s",
    "d7_chrom_amp",
    "d7_snr",
    "d7_lsnr",
    "d7_sub_agree",
    "d7_sub_snr_2nd",
    "d7_plv8",
    "d7_ecoh8",
    "d7_a_nb",
    "d7_h34",
    "d7_max_q_crest",
    "d7_rho_chrom",
    "d7_illum_snr",
    "d7_a_norm",
    "d7_zp_norm",
    "d7_angle_deg",
    "d7_c_pair",
    "d7_min_pair_snr",
    "d7_third_roi_snr",
    "d7_third_amp_ratio",
    "d7_third_cos",
    "d7_min_chrom_cos",
    "d7_min_rgb_cos",
    "d7_bg_snr",
    "d7_bg_coh_raw",
    "d7_bg_coh_post",
    "d7_bg_eta",
    "d7_rival_snr",
    "d8_roundness",
    "d8_sub55_ratio",
    "d8_rival_twin_ratio",
    "d8_bg_peak_snr",
    "d8_bg_peak_bpm",
    "d8_bg_lag_s",
)


def py_d8_fail_reasons_and_axes(ev: dis.Evidence, disable: Sequence[str] = ()) -> Tuple[List[str], Dict[str, bool]]:
    """Reference per-axis fail-reason list computed directly from Python b140bf8 Evidence."""
    off = set(disable)
    vals = (
        ev.bpm,
        ev.amp,
        ev.snr_full,
        ev.local_snr,
        ev.sub_agree,
        ev.sub_snr_2nd,
        ev.a_long,
        ev.rho_chrom,
        ev.cos_bvp2,
        ev.cos_bvp3,
        ev.c_roi,
        ev.roi_med_snr,
        ev.d7_bpm,
        ev.d7_slope_bpm_s,
        ev.d7_chrom_amp,
        ev.d7_snr,
        ev.d7_lsnr,
        ev.d7_sub_agree,
        ev.d7_sub_snr_2nd,
        ev.d7_plv8,
        ev.d7_ecoh8,
        ev.d7_a_nb,
        ev.d7_h34,
        ev.d7_max_q_crest,
        ev.d7_rho_chrom,
        ev.d7_illum_snr,
        ev.d7_a_norm,
        ev.d7_zp_norm,
        ev.d7_angle_deg,
        ev.d7_c_pair,
        ev.d7_min_pair_snr,
        ev.d7_third_roi_snr,
        ev.d7_third_amp_ratio,
        ev.d7_third_cos,
        ev.d7_min_chrom_cos,
        ev.d7_min_rgb_cos,
        ev.d7_bg_snr,
        ev.d7_bg_coh_raw,
        ev.d7_bg_coh_post,
        ev.d7_bg_eta,
        ev.d7_rival_snr,
        ev.d8_roundness,
        ev.d8_sub55_ratio,
        ev.d8_rival_twin_ratio,
        ev.d8_bg_peak_snr,
        ev.d8_bg_peak_bpm,
        ev.d8_bg_lag_s,
    )
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in vals):
        return ["nonfinite"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)
    if not (ev.d7_chrom_amp >= 1e-5 or ev.amp >= 1e-4):
        return ["flat"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)
    if not (55.0 <= ev.d7_bpm <= 165.0):
        return ["out_of_band"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)

    reasons: List[str] = []
    if ev.d7_bg_present and "bg_veto" not in off:
        if (ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_post >= 0.72) or (
            ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_raw >= 0.70 and ev.d7_bg_eta < 0.35
        ):
            reasons.append("bg:ambient_coherent")
    if ev.d7_bg_present and "bg_residual_veto" not in off:
        same_wall = abs(ev.d7_bpm - ev.d8_bg_peak_bpm) <= 8.0
        octave_wall = (
            min(abs(ev.d7_bpm - 0.5 * ev.d8_bg_peak_bpm), abs(ev.d7_bpm - 2.0 * ev.d8_bg_peak_bpm)) <= 3.0
        )
        if (ev.d8_bg_peak_snr >= 14.0 and (same_wall or octave_wall)) or (
            ev.d8_bg_peak_snr >= 8.0 and same_wall and ev.d7_bg_eta < 0.80
        ):
            reasons.append("bg:wall_residual_or_harmonic")

    core_limits_active = ("unconditional_limits" not in off) or (not ev.d7_bg_present)
    rival_exempt = ("rsa_twin_exempt" not in off) and (ev.d8_rival_twin_ratio >= 0.25)

    if not (ev.d7_snr >= 12.0):
        reasons.append("spec:low_snr")
    if not (ev.d7_lsnr >= 6.0):
        reasons.append("spec:broad_sidelobes")
    if "sub55_harmonic" not in off and ev.d8_sub55_ratio > 1.0:
        reasons.append("spec:sub55_fundamental")
    if not (ev.d7_sub_agree >= 4):
        reasons.append("temp:subwindow_disagree")
    if not (ev.d7_sub_snr_2nd >= 3.5):
        reasons.append("temp:subwindow_weak")
    if "temporal_coherence" not in off and (not (ev.d7_plv8 >= 0.78) or not (ev.d7_ecoh8 >= 0.68)):
        reasons.append("temp:phase_incoherent")
    if "temporal_coherence" not in off and not (ev.d7_a_nb >= 0.48):
        reasons.append("temp:short_coherence")
    if "thin_dechirp" not in off and (abs(ev.d7_slope_bpm_s) >= 0.35 and ev.d7_ecoh8 < 0.92):
        reasons.append("temp:dechirp_unsteady")
    if "thin_two_roi" not in off and (
        ev.d7_third_amp_ratio < 0.35 and not (ev.d7_plv8 >= 0.90 and ev.d7_ecoh8 >= 0.80 and ev.d7_a_nb >= 0.75)
    ):
        reasons.append("temp:two_roi_unsteady")
    if "codec_sawtooth" not in off and (ev.d7_max_q_crest > 2.98 or (ev.d7_h34 > 0.14 and ev.d7_snr >= 35.0)):
        reasons.append("temp:codec_sawtooth")
    if not (ev.d7_rho_chrom >= 0.04):
        reasons.append("bvp:illumination_axis")
    if "illum_flicker" not in off and (ev.d7_rho_chrom < 0.13 and ev.d7_illum_snr >= 55.0):
        reasons.append("bvp:illum_flicker")
    if "turning_hue" not in off and ev.d8_roundness > 0.70:
        reasons.append("bvp:turning_hue")
    if "legacy_cos_bvp2" in off and not (ev.cos_bvp2 >= 0.82):
        reasons.append("bvp:legacy_cos_bvp2")
    if "angle_cone" not in off and (142.0 < ev.d7_angle_deg < 178.0):
        reasons.append("bvp:nonphys_angle")
    if core_limits_active and "screen_envelope" not in off and (
        ev.d7_rival_snr >= 25.0 and ev.d7_snr >= 150.0 and not rival_exempt
    ):
        reasons.append("bvp:dual_oscillator_spoof")
    if core_limits_active and "screen_envelope" not in off and (
        ev.d7_illum_snr > 1.05 * ev.d7_snr and ev.d7_illum_snr >= 1500.0 and ev.d7_a_norm >= 0.0070
    ):
        reasons.append("bvp:luma_dominant_source")
    if core_limits_active and "screen_envelope" not in off and (ev.d7_rho_chrom > 0.62 and ev.d7_zp_norm >= 0.0040):
        reasons.append("bvp:anti_luma_screen")
    if core_limits_active and "screen_envelope" not in off and (ev.d7_zp_norm > 0.0056 or ev.d7_a_norm > 0.0120):
        reasons.append("bvp:amp_nonphys")
    if (not core_limits_active) and "screen_envelope" not in off and (ev.d7_zp_norm > 0.0150 or ev.d7_a_norm > 0.0250):
        reasons.append("bvp:amp_extreme")
    if "pair_roi_2of3" not in off and (not (ev.d7_c_pair >= 0.82) or not (ev.d7_min_pair_snr >= 4.5)):
        reasons.append("roi:pair_incoherent")
    if "pair_roi_2of3" in off and (not (ev.c_roi >= 0.70) or not (ev.roi_med_snr >= 6.0)):
        reasons.append("roi:legacy_c_roi")
    if "roi_rgb_consistency" not in off and not (ev.d7_min_chrom_cos >= 0.58):
        reasons.append("roi:chrom_inconsistent")
    if "roi_rgb_consistency" not in off and (ev.d7_min_rgb_cos < 0.45 and ev.d7_illum_snr >= 12.0):
        reasons.append("roi:rgb_antiphase")

    axes = dict(
        integrity=True,
        bg=not any(r.startswith("bg:") for r in reasons),
        spec=not any(r.startswith("spec:") for r in reasons),
        temp=not any(r.startswith("temp:") for r in reasons),
        bvp=not any(r.startswith("bvp:") for r in reasons),
        roi=not any(r.startswith("roi:") for r in reasons),
    )
    return reasons, axes


def _make_resampled_pulse(seed: int, fs: float, bpm: float = 84.0) -> List[List[List[float]]]:
    rng = d7p._prng(f"d8_fs_{fs}", seed)
    n = int(round(20.0 * fs))
    phi0 = rng.uniform(0.0, d7p.TAU)
    col = d6.pulse_colour(rng)
    mod = rng.uniform(0.0035, 0.0055)
    cube = []
    for _ in range(3):
        gain = rng.uniform(0.85, 1.15)
        roi = []
        for c in range(3):
            ch = [
                d7p.DC[c]
                * (
                    1.0
                    + mod
                    * col[c]
                    * gain
                    * (
                        math.sin(d7p.TAU * bpm / 60.0 * (i / fs) + phi0)
                        + 0.2 * math.sin(2.0 * (d7p.TAU * bpm / 60.0 * (i / fs) + phi0))
                    )
                )
                + rng.gauss(0.0, 0.22)
                for i in range(n)
            ]
            roi.append(ch)
        cube.append(roi)
    return cube


def _make_clipped_pulse(seed: int) -> List[List[List[float]]]:
    _, cube = d6.positive("pos_clean", seed)
    out = []
    for r in range(3):
        roi = []
        for c in range(3):
            if c == 0:
                roi.append([min(255.0, max(0.0, v + 95.0)) for v in cube[r][c]])
            elif c == 2:
                roi.append([min(255.0, max(0.0, v - 105.0)) for v in cube[r][c]])
            else:
                roi.append([min(255.0, max(0.0, v)) for v in cube[r][c]])
        out.append(roi)
    return out


def iter_parity_vectors() -> Iterator[Dict[str, Any]]:
    """Yield >= 340 canonical deterministic parity vectors lazily (low peak RSS)."""
    s2 = (81000, 81001)
    s3 = (81010, 81011, 81012)
    s4 = (81020, 81021, 81022, 81023)

    def mk_valid(
        vid: str,
        category: str,
        rgb: Any,
        *,
        fs: float = 30.0,
        bg_rgb: Any = None,
        allow_dechirp: bool = True,
        allow_bg_retime: bool = True,
        disable: Sequence[str] = (),
    ) -> Dict[str, Any]:
        return dict(
            id=vid,
            category=category,
            kind="valid",
            rgb=rgb,
            fs=fs,
            bg_rgb=bg_rgb,
            allow_dechirp=allow_dechirp,
            allow_bg_retime=allow_bg_retime,
            disable=list(disable),
        )

    # 1. Blind, laptop-distance (6% share), & mismatched wall patches (W1, W2, W5) — 33 vectors
    wall_blind_specs = [
        ("W1_S3_unlit", d7a.spoof("S3 random screen", {"p": d7a.unlit_wall}), "p"),
        ("W1_S3_black", d7a.spoof("S3 random screen", {"p": d7a.black_patch}), "p"),
        ("W1_S3_white", d7a.spoof("S3 random screen", {"p": d7a.white_patch}), "p"),
        ("W1_S12_unlit", d7a.spoof("S12 live, random screen", {"p": d7a.unlit_wall}), "p"),
        ("W1_S12_black", d7a.spoof("S12 live, random screen", {"p": d7a.black_patch}), "p"),
        ("W1_S12_white", d7a.spoof("S12 live, random screen", {"p": d7a.white_patch}), "p"),
        ("W2_S3_laptop6", d7a.spoof("S3 random screen", {"p": d7a.laptop_wall}), "p"),
        ("W2_S12_laptop6", d7a.spoof("S12 live, random screen", {"p": d7a.laptop_wall}), "p"),
        ("W5_2ndlight_bare", d7a.second_light(False), "sees the weak lamp only"),
        ("W5_2ndlight_live", d7a.second_light(True), "sees the weak lamp only"),
        ("W1_S0_unlit", d7a.spoof("S0 pulse colour, faint", {"p": d7a.unlit_wall}), "p"),
    ]
    for name, fn, pk in wall_blind_specs:
        for s in s3:
            _, face, patches = fn(s)
            yield mk_valid(f"{name}_{s}", f"wall_blind:{name}", face, bg_rgb=patches[pk])

    # 2. Lit walls (0 lag, row lag, arbitrary phase lag, tinted, 15% dim, multi-patch, W6..W9) — 54 vectors
    wall_lit_specs = [
        ("BG_S0_0lag", d7a.spoof("S0 pulse colour, faint", {"p": d7a.lit_wall}), "p"),
        ("BG_S0_anylag", d7a.spoof("S0 pulse colour, faint", {"p": d7a.any_phase}), "p"),
        ("BG_S3_0lag", d7a.spoof("S3 random screen", {"p": d7a.lit_wall}), "p"),
        ("BG_S3_anylag", d7a.spoof("S3 random screen", {"p": d7a.any_phase}), "p"),
        ("BG_WEAK_S3_k15", d7a.spoof("S3 random screen, faint", {"p": d7a.wall_at(0.15)}), "p"),
        ("BG_S11_0lag", d7a.spoof("S11 live, green lamp", {"p": d7a.lit_wall}), "p"),
        ("BG_S11_anylag", d7a.spoof("S11 live, green lamp", {"p": d7a.any_phase}), "p"),
        ("BG_S12_rowlag", d7a.spoof("S12 live, random screen", {"p": d7a.row_lag}), "p"),
        ("BG_S12_anylag", d7a.spoof("S12 live, random screen", {"p": d7a.any_phase}), "p"),
        ("BG_S12_tinted_lag", d7a.spoof("S12 live, random screen", {"p": d7a.any_phase_tinted}), "p"),
        ("BG_S0_live_anylag", d7a.spoof("S0 live, pulse colour", {"p": d7a.any_phase}), "p"),
        ("W6_two_lights", d7a.two_lights, "sees both"),
        ("W7_skin_in_patch_20", d7a.skin_in_patch(0.20), "20% skin"),
        ("W8_moving_wall", d7a.moving_wall, "moves"),
        ("W9_dark_clean_div5", d7a.dark_skin("pos_clean", 1.0 / 5.0), "dark wall"),
        ("W9_dark_low_snr", d7a.dark_skin("pos_low_snr", 1.0), "dark wall"),
        ("W9_dark_no_pulse", d7a.dark_skin("pos_moderate_snr", 0.0), "dark wall"),
    ]
    for name, fn, pk in wall_lit_specs:
        for idx, s in enumerate(s3):
            _, face, patches = fn(s)
            patch = patches[pk]
            if idx == 2 and name in ("BG_S11_anylag", "BG_S12_anylag", "BG_S0_live_anylag"):
                patch2 = [[v * 1.04 + 0.3 for v in ch] for ch in patch]
                yield mk_valid(f"{name}_multi_{s}", f"wall_lit_multi:{name}", face, bg_rgb=[patch, patch2])
            else:
                yield mk_valid(f"{name}_{s}", f"wall_lit:{name}", face, bg_rgb=patch)
    for name, fn in (
        ("BG_S1_green_0lag", d7p.make_bg_bare_lamp("p8_s1", lambda rng, s: d6.tilted(rng, 0.30))),
        ("BG_S2_magenta_0lag", d7p.make_bg_bare_lamp("p8_s2", lambda rng, s: d6.tilted(rng, -0.30))),
    ):
        for s in s2:
            _, face, bg = fn(s)
            yield mk_valid(f"{name}_{s}", f"wall_lit:{name}", face, bg_rgb=bg)

    # 3. D7 audit second-order threats (H1..H4, L4, L5, J1..J3, N1..N6) — 54 vectors
    d7_threat_specs = [
        ("H1_slow_34_44", d7a.heart(34.0, 44.0), None),
        ("H1_edge_45", d7a.heart(45.0, 45.0), None),
        ("H3_fast_170_190", d7a.heart(170.0, 190.0), None),
        ("H4_paced_bare", d7a.paced_breathing(False), None),
        ("H4_paced_live", d7a.paced_breathing(True), None),
        ("L4_turning_hue", d7a.turning_hue, None),
        ("L4_turning_hue_laptop", d7a.turning_hue, "laptop"),
        ("L5_screen_double", d7a.screen_at_double, None),
        ("J1_strong_3x", d7a.strong_pulse(3.0), None),
        ("J2_bright_pulse", d7a.bright_pulse(0.30, 0.60), None),
        ("J3_breathing_RSA", d7a.breathing_swing, None),
        ("N1_gliding_noise", d7a.gliding_noise, None),
        ("N1_gliding_noise_qwall", d7a.gliding_noise, "quiet wall"),
        ("N2_gliding_nod", d7a.gliding_nod, None),
        ("N3_gliding_led", d7a.gliding_led, None),
        ("N4_covered_smix50", d7a.REGION_ROWS["N4 covered region, smix50"], None),
        ("N5_covered_narrow", d7a.REGION_ROWS["N5 covered region, narrowband"], None),
        ("N6_chewing", d7a.chewing, None),
    ]
    for name, fn, pk in d7_threat_specs:
        for s in s3:
            item = fn(s)
            face = item[1]
            patch = None if pk is None else item[2][pk]
            yield mk_valid(f"{name}_{s}", f"d7_audit:{name}", face, bg_rgb=patch)

    # 4. All 14 D6 audit spoofs (S0..S13), all 9 HARD negatives + F4, weak ambient — 75 vectors
    for name, fn in d6.SPOOFS.items():
        tag = name.split()[0]
        for s in s3:
            _, cube = fn(s)
            yield mk_valid(f"d6_spoof_{tag}_{s}", f"d6_spoof:{name}", cube)
    for name in d6.HARD:
        for s in s2:
            yield mk_valid(f"d6_hard_{name}_{s}", f"d6_hard:{name}", d6.negative(name, s))
    for s in s2:
        yield mk_valid(f"d6_f4_jump12_{s}", "d6_hard:F4_jump1.2", d6.negative("neg_phase_jump_bvp", s, jump=1.2))
        yield mk_valid(f"d6_f4_step96_{s}", "d6_hard:F4_step96", d6.scrambled(s, 96.0))
    for name, fn in d6.WEAK_LIGHT.items():
        tag = name.replace(" ", "_")
        for s in s2:
            _, cube = fn(s)
            yield mk_valid(f"d6_weak_{tag}_{s}", f"d6_weak:{name}", cube)

    # 5. Core & stressed real pulses (P0..P11 + low SNR + common-starved) — 54 vectors
    pulse_keys = [
        "P0 none, clean",
        "P0 none, moderate",
        "P1 colour at 57 deg",
        "P2 colour, UBFC-Phys rest",
        "P2 colour, CMU India",
        "P2 colour, CMU Sierra Leone",
        "P3 brightness part, any phase",
        "P4 pulse / 3, clean",
        "P5 pulse / 5, clean",
        "P6 uneven frame times",
        "P7 one 2 s movement",
        "P8 ramp 0.5 BPM/s",
        "P9 ramp 1.0 BPM/s",
        "P10 one region lost",
        "P11 breathing swing 4 BPM",
    ]
    for name in pulse_keys:
        fn = d6.PULSES[name]
        tag = name.replace(" ", "_").replace(",", "").replace("/", "div")
        for s in s3:
            _, cube = fn(s)
            yield mk_valid(f"pulse_{tag}_{s}", f"pulse:{name}", cube)
    for suite in ("pos_low_snr", "pos_high_common_starved", "pos_low_common_starved"):
        for s in s3:
            _, cube = d6.positive(suite, s)
            yield mk_valid(f"pulse_{suite}_{s}", f"pulse:{suite}", cube)

    # 6. Frame rates (24/25/30/45/60 fps), harmonics, & ablation option vectors — 28 vectors
    for fps in (24.0, 30.0, 60.0):
        for s in s3:
            _, cube = d7a.filmed(s, 160.0, fps)
            yield mk_valid(f"H2_160bpm_{int(fps)}fps_{s}", f"fps:{int(fps)}", cube, fs=fps)
    for s in s3:
        _, cube_h = d7p.make_harmonic_heavy_pulse(s, 70.0)
        yield mk_valid(f"harm_70bpm_{s}", "harmonic:70bpm_2nd", cube_h, fs=30.0)
    for s in s2:
        yield mk_valid(f"fps25_84bpm_{s}", "resample:25fps", _make_resampled_pulse(s, 25.0, 84.0), fs=25.0)
        yield mk_valid(f"fps45_102bpm_{s}", "resample:45fps", _make_resampled_pulse(s, 45.0, 102.0), fs=45.0)

    # Option & ablation switches parity (12 vectors)
    _, ramp_c = d6.PULSES["P9 ramp 1.0 BPM/s"](81090)
    yield mk_valid("opt_no_dechirp_p9", "option:allow_dechirp=false", ramp_c, allow_dechirp=False)
    _, s12_f, s12_p = d7a.spoof("S12 live, random screen", {"p": d7a.any_phase})(81091)
    yield mk_valid("opt_no_retime_s12", "option:allow_bg_retime=false", s12_f, bg_rgb=s12_p["p"], allow_bg_retime=False)
    _, s3_b_f, s3_b_p = d7a.spoof("S3 random screen", {"p": d7a.unlit_wall})(81092)
    yield mk_valid("abl_uncond_limits", "ablation:unconditional_limits", s3_b_f, bg_rgb=s3_b_p["p"], disable=("unconditional_limits",))
    _, s3_k15_f, s3_k15_p = d7a.spoof("S3 random screen, faint", {"p": d7a.wall_at(0.15)})(81093)
    yield mk_valid("abl_bg_residual", "ablation:bg_residual_veto", s3_k15_f, bg_rgb=s3_k15_p["p"], disable=("bg_residual_veto",))
    yield mk_valid("abl_turning_hue", "ablation:turning_hue", d7a.turning_hue(81094)[1], disable=("turning_hue",))
    yield mk_valid("abl_sub55", "ablation:sub55_harmonic", d7a.heart(34.0, 44.0)(81095)[1], disable=("sub55_harmonic",))
    yield mk_valid("abl_rsa_twin", "ablation:rsa_twin_exempt", d7a.breathing_swing(81096)[1], disable=("rsa_twin_exempt",))
    yield mk_valid("abl_thin_dechirp", "ablation:thin_dechirp", d7a.gliding_led(81097)[1], disable=("thin_dechirp",))
    yield mk_valid("abl_thin_two_roi", "ablation:thin_two_roi", d7a.chewing(81098)[1], disable=("thin_two_roi",))
    yield mk_valid("abl_codec", "ablation:codec_sawtooth", d6.SPOOFS["S8 keyframe pumping"](81099)[1], disable=("codec_sawtooth",))
    yield mk_valid("abl_temp_coh", "ablation:temporal_coherence", d6.SPOOFS["S10 narrowband noise"](81100)[1], disable=("temporal_coherence",))
    yield mk_valid("abl_roi_rgb", "ablation:roi_rgb_consistency", d6.SPOOFS["S5 nod over redder skin"](81101)[1], disable=("roi_rgb_consistency",))

    # 7. Degenerate & clipped valid inputs — 8 vectors
    yield mk_valid("edge_flat_const", "edge:flat", [[[128.0] * 600 for _ in range(3)] for _ in range(3)])
    yield mk_valid("edge_clipped_255", "edge:clipped_255", [[[255.0] * 600 for _ in range(3)] for _ in range(3)])
    yield mk_valid("edge_clipped_0", "edge:clipped_0", [[[0.0] * 600 for _ in range(3)] for _ in range(3)])
    # Flat face with lit wall verifies flat-exit preserves d8_bg_peak_* and d8_bg_lag_s
    _, _, s3_lit_p = d7a.spoof("S3 random screen", {"p": d7a.lit_wall})(81105)
    yield mk_valid("edge_flat_with_lit_bg", "edge:flat_with_bg", [[[128.0] * 600 for _ in range(3)] for _ in range(3)], bg_rgb=s3_lit_p["p"])
    for s in s4:
        yield mk_valid(f"edge_clipped_ch_{s}", "edge:clipped_channel", _make_clipped_pulse(s))

    # 8. Invalid input vectors (must raise ValueError in Python AND RangeError in JS) — 20 vectors
    _, clean_ref = d6.positive("pos_clean", 81200)
    _, cube60_ref = d7a.filmed(81201, 140.0, 60.0)
    bg_ref = [[120.0] * 600 for _ in range(3)]

    def mk_invalid(vid: str, category: str, rgb: Any, fs: Any = 30.0, bg_rgb: Any = None, inject_bad: str = "") -> Dict[str, Any]:
        return dict(id=vid, category=category, kind="invalid_input", rgb=rgb, fs=fs, bg_rgb=bg_rgb, inject_bad=inject_bad)

    yield mk_invalid("inv_unstated_60fps", "invalid:unstated_60fps", cube60_ref, fs=30.0)
    yield mk_invalid("inv_two_rois", "invalid:shape", clean_ref[:2], fs=30.0)
    yield mk_invalid("inv_two_channels", "invalid:shape", [clean_ref[0][:2], clean_ref[1], clean_ref[2]], fs=30.0)
    yield mk_invalid("inv_short_frames", "invalid:shape", [[ch[:300] for ch in roi] for roi in clean_ref], fs=30.0)
    yield mk_invalid("inv_fs_low", "invalid:fs", clean_ref, fs=10.0)
    yield mk_invalid("inv_fs_high", "invalid:fs", clean_ref, fs=150.0)
    yield mk_invalid("inv_fs_nan", "invalid:fs", clean_ref, fs=30.0, inject_bad="fs_nan")
    yield mk_invalid("inv_fs_bool", "invalid:fs", clean_ref, fs=30.0, inject_bad="fs_bool")
    yield mk_invalid("inv_fs_str", "invalid:fs", clean_ref, fs=30.0, inject_bad="fs_str")
    yield mk_invalid("inv_bg_empty", "invalid:bg", clean_ref, fs=30.0, bg_rgb=[])
    yield mk_invalid("inv_bg_short", "invalid:bg", clean_ref, fs=30.0, bg_rgb=[[120.0] * 300 for _ in range(3)])
    yield mk_invalid("inv_rgb_nan", "invalid:nonfinite", clean_ref, fs=30.0, inject_bad="rgb_nan")
    yield mk_invalid("inv_rgb_inf", "invalid:nonfinite", clean_ref, fs=30.0, inject_bad="rgb_inf")
    yield mk_invalid("inv_rgb_ninf", "invalid:nonfinite", clean_ref, fs=30.0, inject_bad="rgb_ninf")
    yield mk_invalid("inv_rgb_bool_true", "invalid:type", clean_ref, fs=30.0, inject_bad="rgb_bool_true")
    yield mk_invalid("inv_rgb_bool_false", "invalid:type", clean_ref, fs=30.0, inject_bad="rgb_bool_false")
    yield mk_invalid("inv_rgb_str", "invalid:type", clean_ref, fs=30.0, inject_bad="rgb_str")
    yield mk_invalid("inv_rgb_null", "invalid:type", clean_ref, fs=30.0, inject_bad="rgb_null")
    yield mk_invalid("inv_bg_nan", "invalid:nonfinite", clean_ref, fs=30.0, bg_rgb=bg_ref, inject_bad="bg_nan")
    yield mk_invalid("inv_bg_bool", "invalid:type", clean_ref, fs=30.0, bg_rgb=bg_ref, inject_bad="bg_bool")

    # 9. Poisoned Evidence vectors (NaN/Inf in Evidence -> must fail closed with reason="nonfinite") — 8 vectors
    for field, val_tag in (
        ("d7_snr", "nan"),
        ("d8_roundness", "nan"),
        ("d8_sub55_ratio", "inf"),
        ("d8_rival_twin_ratio", "nan"),
        ("d8_bg_peak_snr", "inf"),
        ("d8_bg_peak_bpm", "nan"),
        ("d8_bg_lag_s", "nan"),
        ("cos_bvp2", "nan"),
    ):
        yield dict(
            id=f"poison_{field}_{val_tag}",
            category="nan_evidence",
            kind="nan_evidence",
            rgb=clean_ref,
            fs=30.0,
            bg_rgb=None,
            poison_field=field,
            poison_value=val_tag,
        )


def _apply_bad_py(rgb: Any, bg: Any, fs: Any, inject_bad: str) -> Tuple[Any, Any, Any]:
    if not inject_bad:
        return rgb, bg, fs
    rgb_c = [[list(ch) for ch in roi] for roi in rgb]
    bg_c = None if bg is None else [list(ch) for ch in bg]
    if inject_bad == "fs_nan":
        return rgb_c, bg_c, math.nan
    if inject_bad == "fs_bool":
        return rgb_c, bg_c, True
    if inject_bad == "fs_str":
        return rgb_c, bg_c, "30.0"
    if inject_bad == "rgb_nan":
        rgb_c[1][2][100] = math.nan
    elif inject_bad == "rgb_inf":
        rgb_c[0][1][200] = math.inf
    elif inject_bad == "rgb_ninf":
        rgb_c[2][0][300] = -math.inf
    elif inject_bad == "rgb_bool_true":
        rgb_c[1][1][50] = True
    elif inject_bad == "rgb_bool_false":
        rgb_c[0][2][51] = False
    elif inject_bad == "rgb_str":
        rgb_c[2][1][52] = "122.0"
    elif inject_bad == "rgb_null":
        rgb_c[1][0][53] = None
    elif inject_bad == "bg_nan":
        bg_c[1][50] = math.nan
    elif inject_bad == "bg_bool":
        bg_c[2][50] = False
    return rgb_c, bg_c, fs


def export_batch(out_dir: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    batch_path = out_dir / "d8_parity_batch.jsonl"
    meta_path = out_dir / "d8_export_meta.json"

    t0 = time.perf_counter()
    counts = dict(total=0, valid=0, invalid_input=0, nan_evidence=0)
    category_counts: Dict[str, int] = {}

    with batch_path.open("w", encoding="utf-8") as fout:
        for vec in iter_parity_vectors():
            counts["total"] += 1
            counts[vec["kind"]] += 1
            top_cat = vec["category"].split(":")[0]
            category_counts[top_cat] = category_counts.get(top_cat, 0) + 1

            if vec["kind"] == "valid":
                ev = dis.extract_evidence(
                    vec["rgb"],
                    fs=vec["fs"],
                    bg_rgb=vec["bg_rgb"],
                    allow_dechirp=vec["allow_dechirp"],
                    allow_bg_retime=vec["allow_bg_retime"],
                )
                dec = dis.evaluate_d8(ev, disable=vec["disable"])
                fail_reasons, axes = py_d8_fail_reasons_and_axes(ev, disable=vec["disable"])
                assert dec.accepted == (len(fail_reasons) == 0), f"mismatch on {vec['id']}"
                assert dec.reason == ("ok" if dec.accepted else fail_reasons[0]), f"reason mismatch on {vec['id']}"
                ev_dict = {k: getattr(ev, k) for k in SCALAR_FIELDS}
                ev_dict["d7_bg_present"] = bool(ev.d7_bg_present)
                py_rec: Dict[str, Any] = dict(
                    threw=False,
                    accepted=dec.accepted,
                    bpm=dec.bpm,
                    score=dec.score,
                    reason=dec.reason,
                    failReasons=fail_reasons,
                    axes=axes,
                    evidence=ev_dict,
                )
            elif vec["kind"] == "invalid_input":
                rgb_i, bg_i, fs_i = _apply_bad_py(vec["rgb"], vec["bg_rgb"], vec["fs"], vec["inject_bad"])
                threw = False
                err_msg = ""
                try:
                    dis.extract_evidence(rgb_i, fs=fs_i, bg_rgb=bg_i)
                except ValueError as exc:
                    threw = True
                    err_msg = str(exc)
                assert threw, f"Python failed to reject invalid vector {vec['id']}"
                py_rec = dict(threw=threw, errMsg=err_msg)
            elif vec["kind"] == "nan_evidence":
                ev = dis.extract_evidence(vec["rgb"], fs=vec["fs"], bg_rgb=vec["bg_rgb"])
                poison = math.inf if vec["poison_value"] == "inf" else math.nan
                ev_bad = dataclasses.replace(ev, **{vec["poison_field"]: poison})
                dec = dis.evaluate_d8(ev_bad)
                fail_reasons, axes = py_d8_fail_reasons_and_axes(ev_bad)
                assert not dec.accepted and dec.reason == "nonfinite", f"Python failed closed check on {vec['id']}"
                py_rec = dict(
                    threw=False,
                    accepted=dec.accepted,
                    bpm=dec.bpm,
                    score=dec.score,
                    reason=dec.reason,
                    failReasons=fail_reasons,
                    axes=axes,
                )
            else:
                raise RuntimeError(f"Unknown vector kind: {vec['kind']}")

            row = dict(vec, py=py_rec)
            fout.write(json.dumps(row, allow_nan=False) + "\n")

    wall_s = time.perf_counter() - t0
    meta = dict(
        counts=counts,
        category_counts=category_counts,
        python_wall_s=wall_s,
        batch_bytes=batch_path.stat().st_size,
        scalar_fields=list(SCALAR_FIELDS),
    )
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(
        f"Exported {counts['total']} D8 parity vectors ({counts['valid']} valid, "
        f"{counts['invalid_input']} invalid, {counts['nan_evidence']} nan_evidence) "
        f"to {batch_path} ({meta['batch_bytes'] / (1024 * 1024):.2f} MiB) in {wall_s:.2f} s"
    )
    return meta


def main() -> int:
    ap = argparse.ArgumentParser(description="Export deterministic D8 cross-language parity batch to $TMPDIR JSONL.")
    ap.add_argument("--out-dir", default=os.environ.get("TMPDIR", ""))
    args = ap.parse_args()
    if not args.out_dir:
        raise SystemExit("Set TMPDIR or pass --out-dir pointing to external scratch directory")
    export_batch(Path(args.out_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
