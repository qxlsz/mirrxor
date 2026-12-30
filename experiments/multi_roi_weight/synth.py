"""Locked 9-scenario x 30-seed = 270-trial synthetic 7-sub-tile rPPG forward model.

Pure Python 3 standard library, fully deterministic via explicit per-trial RNG seeding.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple

from .dsp import FS, N_FRAMES
from .estimators import TileRGB

PERFUSION_WEIGHTS: Tuple[float, ...] = (
    0.94,  # 0: fh_left
    1.12,  # 1: fh_center (glabella)
    0.94,  # 2: fh_right
    1.10,  # 3: lc_upper (left malar)
    0.85,  # 4: lc_lower (left buccal)
    1.10,  # 5: rc_upper (right malar)
    0.85,  # 6: rc_lower (right buccal)
)

U_BVP: Tuple[float, float, float] = (0.33, 0.77, 0.53)
BASE_BVP_AMP: float = 0.0062

SKIN_FITZ_23: Tuple[float, float, float] = (185.0, 138.0, 112.0)
SKIN_FITZ_56: Tuple[float, float, float] = (64.0, 43.0, 33.0)

SCENARIOS: Tuple[Tuple[str, str], ...] = (
    ("S01_clean_fitzpatrick_ii_iii", "clean"),
    ("S02_half_face_window_shadow", "partial_occlusion"),
    ("S03_specular_glare_eyeglass_rim", "partial_occlusion"),
    ("S04_single_cheek_jaw_smile_motion", "partial_occlusion"),
    ("S05_fitzpatrick_v_vi_dark_skin", "dark_skin"),
    ("S06_fitzpatrick_v_vi_plus_shadow", "dark_skin"),
    ("S07_decoy_flicker_plus_pulse", "decoy_pulse"),
    ("S08_decoy_flicker_no_pulse", "decoy_null"),
    ("S09_clean_noise_only_null", "noise_null"),
)

N_SEEDS_DEFAULT: int = 30


@dataclass(frozen=True)
class Trial:
    scenario_id: str
    group: str
    seed: int
    hr_true: Optional[float]
    f_decoy: Optional[float]
    corrupted_tiles: Tuple[int, ...]
    decoy_tile: Optional[int]
    tiles_rgb: Tuple[TileRGB, ...]


def _make_bvp_waveform(rng: random.Random, hr_bpm: float, n: int = N_FRAMES) -> List[float]:
    f0 = hr_bpm / 60.0
    phi0 = rng.uniform(0.0, 2.0 * math.pi)
    phi2 = rng.uniform(-0.35, 0.35)
    hrv_freq = rng.uniform(0.10, 0.22)
    hrv_amp_hz = rng.uniform(0.4, 0.7) / 60.0
    hrv_phi = rng.uniform(0.0, 2.0 * math.pi)

    dt = 1.0 / FS
    two_pi = 2.0 * math.pi
    sin = math.sin
    phase = phi0
    out = [0.0] * n
    for i in range(n):
        t = i * dt
        inst_f = f0 + hrv_amp_hz * sin(two_pi * hrv_freq * t + hrv_phi)
        out[i] = sin(phase) + 0.22 * sin(2.0 * phase + phi2)
        phase += two_pi * inst_f * dt
    return out


def _make_lowfreq_band_noise(
    rng: random.Random,
    n: int,
    f_lo: float,
    f_hi: float,
    n_modes: int = 12,
) -> List[float]:
    dt = 1.0 / FS
    two_pi = 2.0 * math.pi
    modes = [
        (rng.uniform(f_lo, f_hi), rng.uniform(0.0, two_pi), rng.uniform(0.5, 1.3))
        for _ in range(n_modes)
    ]
    out = [0.0] * n
    for freq, phi, amp in modes:
        step = two_pi * freq * dt
        cw = math.cos(step)
        sw = math.sin(step)
        c = math.cos(phi)
        s = math.sin(phi)
        for i in range(n):
            out[i] += amp * s
            c, s = c * cw - s * sw, s * cw + c * sw
    rms = math.sqrt(sum(v * v for v in out) / n)
    if rms > 1e-12:
        inv = 1.0 / rms
        out = [v * inv for v in out]
    return out


def _pick_decoy_bpm(rng: random.Random, hr_true: Optional[float]) -> float:
    for _ in range(100):
        cand = rng.uniform(54.0, 156.0)
        if hr_true is None or abs(cand - hr_true) >= 20.0:
            return cand
    return 145.0 if (hr_true is None or hr_true < 100.0) else 60.0


def _stable_seed(scenario_id: str, seed: int) -> int:
    h = 2166136261
    for ch in f"{scenario_id}:{seed}":
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def generate_trial(scenario_id: str, group: str, seed: int) -> Trial:
    """Generate one deterministic 7-tile x 600-frame synthetic rPPG trial."""
    rng = random.Random(_stable_seed(scenario_id, seed))

    has_pulse = scenario_id not in ("S08_decoy_flicker_no_pulse", "S09_clean_noise_only_null")
    hr_true = rng.uniform(56.0, 132.0) if has_pulse else None
    bvp = _make_bvp_waveform(rng, hr_true) if hr_true is not None else [0.0] * N_FRAMES

    sway_freq = rng.uniform(0.15, 0.45)
    sway_phi = rng.uniform(0.0, 2.0 * math.pi)
    two_pi = 2.0 * math.pi
    dt = 1.0 / FS
    sin = math.sin
    sway_m = [1.0 + 0.0025 * sin(two_pi * sway_freq * (i * dt) + sway_phi) for i in range(N_FRAMES)]

    is_dark = scenario_id in ("S05_fitzpatrick_v_vi_dark_skin", "S06_fitzpatrick_v_vi_plus_shadow")
    base_skin = SKIN_FITZ_56 if is_dark else SKIN_FITZ_23
    skin_scale = rng.uniform(0.90, 1.10) if is_dark else rng.uniform(0.92, 1.08)
    melanin_bvp_factor = rng.uniform(0.30, 0.38) if is_dark else 1.0

    if is_dark:
        tile_illum = [0.88, 1.12, 0.88, 1.10, 0.62, 1.10, 0.62]
        tile_read_noise = [0.095, 0.085, 0.095, 0.085, 0.145, 0.085, 0.145]
    else:
        tile_illum = [0.96, 1.04, 0.96, 1.02, 0.92, 1.02, 0.92]
        tile_read_noise = [0.09, 0.09, 0.09, 0.09, 0.10, 0.09, 0.10]

    tile_tint: List[Tuple[float, float, float]] = [(1.0, 1.0, 1.0) for _ in range(7)]
    tile_extra_r: List[Optional[List[float]]] = [None] * 7
    tile_extra_g: List[Optional[List[float]]] = [None] * 7
    tile_extra_b: List[Optional[List[float]]] = [None] * 7

    corrupted_tiles: Tuple[int, ...] = ()
    decoy_tile: Optional[int] = None
    f_decoy: Optional[float] = None

    if scenario_id == "S02_half_face_window_shadow":
        shadow_tiles = (0, 3, 4) if (seed % 2 == 0) else (2, 5, 6)
        corrupted_tiles = shadow_tiles
        for k in range(7):
            if k in shadow_tiles:
                tile_illum[k] = rng.uniform(0.14, 0.22)
                tile_tint[k] = (0.88, 0.96, 1.12)
                tile_read_noise[k] = 0.36
                nr = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=10)
                ng = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=10)
                nb = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=10)
                scale_sh = rng.uniform(1.6, 2.4)
                tile_extra_r[k] = [scale_sh * v for v in nr]
                tile_extra_g[k] = [scale_sh * 1.15 * v for v in ng]
                tile_extra_b[k] = [scale_sh * 1.35 * v for v in nb]
            elif k == 1:
                tile_illum[k] = 0.85
            else:
                tile_illum[k] = 1.06

    elif scenario_id == "S03_specular_glare_eyeglass_rim":
        corrupted_tiles = (3, 5)
        tanh = math.tanh
        for k in corrupted_tiles:
            glare_dc = rng.uniform(85.0, 115.0)
            rim_wave = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.2, n_modes=8)
            step_freq = rng.uniform(0.65, 1.85)
            step_phi = rng.uniform(0.0, two_pi)
            rim_amp = rng.uniform(22.0, 36.0)
            deltas = [
                glare_dc + rim_amp * (0.65 * rim_wave[i] + 0.55 * tanh(4.0 * sin(two_pi * step_freq * (i * dt) + step_phi)))
                for i in range(N_FRAMES)
            ]
            tile_extra_r[k] = [d * 1.05 for d in deltas]
            tile_extra_g[k] = deltas
            tile_extra_b[k] = [d * 0.96 for d in deltas]

    elif scenario_id == "S04_single_cheek_jaw_smile_motion":
        lower_k, upper_k = (4, 3) if (seed % 2 == 0) else (6, 5)
        corrupted_tiles = (lower_k, upper_k)

        jaw_wave = _make_lowfreq_band_noise(rng, N_FRAMES, 0.8, 2.4, n_modes=10)
        burst_c1 = rng.uniform(3.0, 8.0)
        burst_c2 = rng.uniform(11.0, 17.0)
        exp = math.exp
        env_jaw = [
            (
                0.45
                + 0.95 * exp(-((i * dt - burst_c1) / 2.2) ** 2)
                + 0.95 * exp(-((i * dt - burst_c2) / 2.4) ** 2)
            )
            * jaw_wave[i]
            for i in range(N_FRAMES)
        ]
        for k, frac in ((lower_k, rng.uniform(0.08, 0.13)), (upper_k, rng.uniform(0.04, 0.065))):
            br = base_skin[0] * skin_scale * tile_illum[k] * frac * 1.20
            bg = base_skin[1] * skin_scale * tile_illum[k] * frac * 0.85
            bb = base_skin[2] * skin_scale * tile_illum[k] * frac * 1.05
            tile_extra_r[k] = [br * v for v in env_jaw]
            tile_extra_g[k] = [bg * v for v in env_jaw]
            tile_extra_b[k] = [bb * v for v in env_jaw]

    elif scenario_id == "S05_fitzpatrick_v_vi_dark_skin":
        for k in (4, 6):
            nr = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=8)
            ng = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=8)
            nb = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=8)
            sc = rng.uniform(0.24, 0.36)
            tile_extra_r[k] = [sc * v for v in nr]
            tile_extra_g[k] = [sc * 1.1 * v for v in ng]
            tile_extra_b[k] = [sc * 1.2 * v for v in nb]

    elif scenario_id == "S06_fitzpatrick_v_vi_plus_shadow":
        shadow_tiles = (0, 3, 4) if (seed % 2 == 0) else (2, 5, 6)
        corrupted_tiles = shadow_tiles
        for k in shadow_tiles:
            tile_illum[k] *= 0.35
            tile_read_noise[k] = 0.22
            nr = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=8)
            ng = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=8)
            nb = _make_lowfreq_band_noise(rng, N_FRAMES, 0.5, 2.8, n_modes=8)
            sc = rng.uniform(0.45, 0.70)
            tile_extra_r[k] = [sc * v for v in nr]
            tile_extra_g[k] = [sc * 1.1 * v for v in ng]
            tile_extra_b[k] = [sc * 1.25 * v for v in nb]

    elif scenario_id in ("S07_decoy_flicker_plus_pulse", "S08_decoy_flicker_no_pulse"):
        decoy_tile = seed % 7
        corrupted_tiles = (decoy_tile,)
        f_decoy = _pick_decoy_bpm(rng, hr_true)
        f_hz = f_decoy / 60.0
        phi_d = rng.uniform(0.0, two_pi)
        amp_d = rng.uniform(0.045, 0.085)

        br = base_skin[0] * skin_scale * tile_illum[decoy_tile] * amp_d * 0.30
        bg = base_skin[1] * skin_scale * tile_illum[decoy_tile] * amp_d * 0.85
        bb = base_skin[2] * skin_scale * tile_illum[decoy_tile] * amp_d * 0.45

        step = two_pi * f_hz * dt
        cw = math.cos(step)
        sw = math.sin(step)
        c = math.cos(phi_d)
        s = math.sin(phi_d)
        w_vals = [0.0] * N_FRAMES
        for i in range(N_FRAMES):
            w_vals[i] = s + 0.15 * (2.0 * s * c)
            c, s = c * cw - s * sw, s * cw + c * sw
        tile_extra_r[decoy_tile] = [br * v for v in w_vals]
        tile_extra_g[decoy_tile] = [bg * v for v in w_vals]
        tile_extra_b[decoy_tile] = [bb * v for v in w_vals]

    tiles_rgb: List[TileRGB] = []
    gauss = rng.gauss
    rnd = round
    for k in range(7):
        tr_mult, tg_mult, tb_mult = tile_tint[k]
        dc_r = base_skin[0] * skin_scale * tile_illum[k] * tr_mult
        dc_g = base_skin[1] * skin_scale * tile_illum[k] * tg_mult
        dc_b = base_skin[2] * skin_scale * tile_illum[k] * tb_mult

        bvp_scale = BASE_BVP_AMP * melanin_bvp_factor * PERFUSION_WEIGHTS[k]
        bvp_r = dc_r * U_BVP[0] * bvp_scale
        bvp_g = dc_g * U_BVP[1] * bvp_scale
        bvp_b = dc_b * U_BVP[2] * bvp_scale

        rn2 = tile_read_noise[k] ** 2
        sig_r = math.sqrt(rn2 + (dc_r if dc_r > 1.0 else 1.0) * 0.00018)
        sig_g = math.sqrt(rn2 + (dc_g if dc_g > 1.0 else 1.0) * 0.00018)
        sig_b = math.sqrt(rn2 + (dc_b if dc_b > 1.0 else 1.0) * 0.00018)

        ex_r = tile_extra_r[k]
        ex_g = tile_extra_g[k]
        ex_b = tile_extra_b[k]

        if ex_r is None:
            rr = [0.0] * N_FRAMES
            gg = [0.0] * N_FRAMES
            bb = [0.0] * N_FRAMES
            for i in range(N_FRAMES):
                sw = sway_m[i]
                bv = bvp[i]
                vr = dc_r * sw + bvp_r * bv + gauss(0.0, sig_r)
                vg = dc_g * sw + bvp_g * bv + gauss(0.0, sig_g)
                vb = dc_b * sw + bvp_b * bv + gauss(0.0, sig_b)
                rr[i] = 0.0 if vr <= 0.0 else (255.0 if vr >= 255.0 else rnd(vr * 256.0) * 0.00390625)
                gg[i] = 0.0 if vg <= 0.0 else (255.0 if vg >= 255.0 else rnd(vg * 256.0) * 0.00390625)
                bb[i] = 0.0 if vb <= 0.0 else (255.0 if vb >= 255.0 else rnd(vb * 256.0) * 0.00390625)
        else:
            rr = [0.0] * N_FRAMES
            gg = [0.0] * N_FRAMES
            bb = [0.0] * N_FRAMES
            assert ex_g is not None and ex_b is not None
            for i in range(N_FRAMES):
                sw = sway_m[i]
                bv = bvp[i]
                vr = dc_r * sw + bvp_r * bv + gauss(0.0, sig_r) + ex_r[i]
                vg = dc_g * sw + bvp_g * bv + gauss(0.0, sig_g) + ex_g[i]
                vb = dc_b * sw + bvp_b * bv + gauss(0.0, sig_b) + ex_b[i]
                rr[i] = 0.0 if vr <= 0.0 else (255.0 if vr >= 255.0 else rnd(vr * 256.0) * 0.00390625)
                gg[i] = 0.0 if vg <= 0.0 else (255.0 if vg >= 255.0 else rnd(vg * 256.0) * 0.00390625)
                bb[i] = 0.0 if vb <= 0.0 else (255.0 if vb >= 255.0 else rnd(vb * 256.0) * 0.00390625)
        tiles_rgb.append((rr, gg, bb))

    return Trial(
        scenario_id=scenario_id,
        group=group,
        seed=seed,
        hr_true=hr_true,
        f_decoy=f_decoy,
        corrupted_tiles=corrupted_tiles,
        decoy_tile=decoy_tile,
        tiles_rgb=tuple(tiles_rgb),
    )


def iter_dataset(n_seeds: int = N_SEEDS_DEFAULT) -> Iterator[Trial]:
    """Stream the full 9-scenario x n_seeds deterministic benchmark suite with O(1) memory."""
    for scenario_id, group in SCENARIOS:
        for seed in range(n_seeds):
            yield generate_trial(scenario_id, group, seed)


def generate_dataset(n_seeds: int = N_SEEDS_DEFAULT) -> List[Trial]:
    return list(iter_dataset(n_seeds=n_seeds))
