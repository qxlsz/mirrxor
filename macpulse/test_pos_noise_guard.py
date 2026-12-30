"""Deterministic regression tests for the hardened Mac POS estimator.

Verifies `macpulse.features.estimate_pos` and `macpulse.pos_decoder.POSDecoder`:
- Pure-noise + 0.25% slow-sway null windows (the `be95f65` 59/200 leak): 0% FA
- Smoothed-shared noise (`smix30/50/60`), independent/shared/smooth noise,
  colored AR(2) narrowband noise (shared and independent-channel)
- Tinted periodic illumination, shared bandlimited illumination, red accent
  flicker, soft-edge single-ROI localized flicker, phase-jump BVP, and
  ROI-phase-scrambled decoys
- Out-of-band rates (36/39/186 BPM), flat windows, AWB steps, out-of-range
  (< 0 / > 255), NaN/Inf, and bad-shape RGB inputs with zero RuntimeWarnings
- Clean synthetic faces across Fitzpatrick I-VI (still, breathing, restless),
  `S01`-style clean face with slow sway, `pulse/controls` 60/90/120 fixtures,
  and end-to-end `POSDecoder.push` streaming (`synthetic_frames(90)` / `"flat"`)
- Canonical abstention vocabulary parity with `mac_app.session_quality` and
  `mac_app.comparison`, plus strict isolation from `PulseDecoder`'s v0.4 gates.

Run offline with:
    python -m unittest macpulse.test_pos_noise_guard
"""
from __future__ import annotations

import math
import unittest
import warnings

import numpy as np

from mac_app.comparison import REASONS as COMPARISON_REASONS
from mac_app.session_quality import QUALITY_ABSTENTION_CAUSES
from macpulse import features as signal
from macpulse.pos_decoder import POSDecoder
from macpulse.verify import FixedFace, synthetic_frames

N = 600
FS = 30.0
GRID = np.arange(N) / FS
TAU = 2.0 * math.pi
U_BVP = np.array([-0.28, -0.84, -0.46], dtype=np.float64)
U_BVP /= np.linalg.norm(U_BVP)

FITZ_PROFILES = {
    1: (np.array([218.0, 178.0, 155.0]), 1.00),
    2: (np.array([195.0, 150.0, 122.0]), 0.95),
    3: (np.array([165.0, 122.0, 95.0]), 0.90),
    4: (np.array([138.0, 96.0, 70.0]), 0.82),
    5: (np.array([108.0, 74.0, 54.0]), 0.70),
    6: (np.array([82.0, 56.0, 41.0]), 0.58),
}


def _ar1(rng: np.random.Generator, n: int, tau_s: float, std: float) -> np.ndarray:
    keep = math.exp(-1.0 / (FS * tau_s))
    kick = std * math.sqrt(1.0 - keep * keep)
    x = float(rng.normal(0.0, std))
    out = np.empty(n, dtype=np.float64)
    for i in range(n):
        out[i] = x
        x = keep * x + kick * float(rng.normal())
    return out


def _ar2_unit(rng: np.random.Generator, hz: float, radius: float) -> np.ndarray:
    a1 = 2.0 * radius * math.cos(TAU * hz / FS)
    a2 = -(radius * radius)
    y0 = y1 = 0.0
    out = np.empty(N, dtype=np.float64)
    for i in range(N + 200):
        y2 = a1 * y1 + a2 * y0 + float(rng.normal())
        y0, y1 = y1, y2
        if i >= 200:
            out[i - 200] = y2
    out -= out.mean()
    return out / max(1e-9, float(out.std()))


def _s09_pure_noise(seed: int) -> np.ndarray:
    """Pure-noise + 0.25% slow respiratory sway null window (be95f65 S09 model)."""
    rng = np.random.default_rng(seed)
    skin = np.array([165.0, 122.0, 95.0]) * float(rng.uniform(0.92, 1.08))
    illum = np.array([0.9867, 0.97, 0.97])[:, None]
    level = illum * skin[None, :]
    sway_hz = float(rng.uniform(0.15, 0.45))
    sway_phi = float(rng.uniform(0.0, TAU))
    sway = 1.0 + 0.0025 * np.sin(TAU * sway_hz * GRID + sway_phi)
    read_sigma = np.array([0.09 / math.sqrt(3.0), 0.095 / math.sqrt(2.0), 0.095 / math.sqrt(2.0)])
    noise = rng.normal(0.0, 1.0, size=(N, 3, 3)) * read_sigma[None, :, None]
    return np.clip(level[None, :, :] * sway[:, None, None] + noise, 0.0, 255.0)


def _s01_clean_light(seed: int) -> tuple[np.ndarray, float]:
    """Clean light face + 0.25% slow respiratory sway (be95f65 S01 model)."""
    rng = np.random.default_rng(seed)
    bpm = float(rng.uniform(56.0, 132.0))
    skin = np.array([165.0, 122.0, 95.0]) * float(rng.uniform(0.92, 1.08))
    illum = np.array([0.9867, 0.97, 0.97])[:, None]
    level = illum * skin[None, :]
    sway = 1.0 + 0.0025 * np.sin(TAU * float(rng.uniform(0.15, 0.45)) * GRID + float(rng.uniform(0.0, TAU)))
    phi = float(rng.uniform(0.0, TAU))
    bvp = np.sin(TAU * (bpm / 60.0) * GRID + phi) + 0.22 * np.sin(2.0 * TAU * (bpm / 60.0) * GRID + 2.0 * phi)
    bvp /= max(1e-9, float(bvp.std()))
    pulse = level[None, :, :] * (0.0055 * U_BVP[None, None, :]) * bvp[:, None, None]
    noise = rng.normal(0.0, 0.06, size=(N, 3, 3))
    return np.clip(level[None, :, :] * sway[:, None, None] + pulse + noise, 0.0, 255.0), bpm


def _smix_noise(seed: int, mix: float) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = np.array([165.0, 122.0, 95.0], dtype=np.float64)
    raw = rng.normal(0.0, 1.0, size=(N, 3, 3))
    sm = np.stack(
        [np.convolve(v, np.ones(9) / 3.0, "same") for v in raw.reshape(N, 9).T],
        axis=1,
    ).reshape(N, 3, 3)
    mixed = mix * sm[:, :1, :] + (1.0 - mix) * sm
    return np.clip(base[None, None, :] + 0.25 * mixed, 0.0, 255.0)


def _ar2_colored_noise(seed: int, shared_weight: float = 0.5) -> np.ndarray:
    rng = np.random.default_rng(seed)
    fitz = int(rng.integers(1, 7))
    base = FITZ_PROFILES[fitz][0] * rng.uniform(0.92, 1.08, size=(3, 1))
    hz = float(rng.uniform(65.0, 145.0)) / 60.0
    rad = float(rng.uniform(0.92, 0.96))
    shared = np.stack([_ar2_unit(rng, hz, rad) for _ in range(3)], axis=1)
    indep = np.stack([np.stack([_ar2_unit(rng, hz, rad) for _ in range(3)], axis=1) for _ in range(3)], axis=1)
    rel = float(rng.uniform(0.005, 0.015))
    sig = shared_weight * shared[:, None, :] + (1.0 - shared_weight) * indep
    return np.clip(base[None, :, :] * (1.0 + rel * sig) + rng.normal(0.0, 0.15, size=(N, 3, 3)), 5.0, 250.0)


def _periodic_illum(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    fitz = int(rng.integers(1, 7))
    base = FITZ_PROFILES[fitz][0] * rng.uniform(0.92, 1.08, size=(3, 1))
    bpm = float(rng.uniform(60.0, 150.0))
    phi0 = float(rng.uniform(0.0, TAU))
    h2 = float(rng.uniform(0.0, 0.2))
    phi2 = float(rng.uniform(-0.6, 0.6))
    ang = TAU * bpm * GRID / 60.0 + phi0
    wave = np.sin(ang) + h2 * np.sin(2.0 * ang + phi2)
    wave = (wave - wave.mean()) / max(1e-9, float(wave.std()))
    rel = float(rng.uniform(0.008, 0.030))
    tint = rng.uniform(0.92, 1.08, size=(1, 1, 3))
    rscale = rng.uniform(0.90, 1.10, size=(1, 3, 1))
    return np.clip(base[None] * (1.0 + rel * rscale * tint * wave[:, None, None]) + rng.normal(0.0, 0.15, size=(N, 3, 3)), 5.0, 250.0)


def _red_flicker(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = FITZ_PROFILES[int(rng.integers(1, 4))][0] * rng.uniform(0.92, 1.08, size=(3, 1))
    bpm = float(rng.uniform(60.0, 150.0))
    col = np.array([1.0, 0.08, 0.12])[None, None, :]
    wave = np.sin(TAU * bpm * GRID / 60.0 + float(rng.uniform(0.0, TAU)))
    rel = float(rng.uniform(0.004, 0.025))
    rscale = rng.uniform(0.60, 1.00, size=(1, 3, 1))
    return np.clip(base[None] * (1.0 + rel * rscale * col * wave[:, None, None]) + rng.normal(0.0, 0.15, size=(N, 3, 3)), 5.0, 250.0)


def _edge_localized_flicker(seed: int) -> np.ndarray:
    """Single-ROI strong green-tinted flicker with 5% soft-edge bleed to one neighbor."""
    rng = np.random.default_rng(seed)
    base = np.array([165.0, 122.0, 95.0], dtype=np.float64)[None, None, :]
    bpm = float(rng.uniform(62.0, 140.0))
    phi = float(rng.uniform(0.0, TAU))
    wave = np.sin(TAU * bpm * GRID / 60.0 + phi) + 0.15 * np.sin(2.0 * (TAU * bpm * GRID / 60.0 + phi))
    strength = float(rng.uniform(0.03, 0.06))
    colour = np.array([0.30, 0.85, 0.45])[None, :]
    out = np.broadcast_to(base, (N, 3, 3)).copy()
    lit = seed % 3
    nbr = (lit + 1) % 3
    out[:, lit, :] += base[0, 0, :] * strength * colour * wave[:, None]
    out[:, nbr, :] += base[0, 0, :] * (0.05 * strength) * colour * wave[:, None]
    out += rng.normal(0.0, 0.08, size=(N, 3, 3))
    return np.clip(out, 1.0, 254.0)


def _phase_jump_bvp(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = FITZ_PROFILES[int(rng.integers(1, 7))][0] * rng.uniform(0.92, 1.08, size=(3, 1))
    bpm = float(rng.uniform(62.0, 145.0))
    rel = float(rng.uniform(0.005, 0.009))
    u = U_BVP * rng.uniform(0.85, 1.15, size=3)
    u /= np.linalg.norm(u)
    wave = np.empty(N, dtype=np.float64)
    idx = 0
    while idx < N:
        end = min(N, idx + int(rng.integers(25, 55)))
        phi = float(rng.uniform(0.0, TAU))
        wave[idx:end] = np.sin(TAU * bpm * GRID[idx:end] / 60.0 + phi)
        idx = end
    return np.clip(base[None] * (1.0 + rel * u[None, None, :] * wave[:, None, None]) + rng.normal(0.0, 0.18, size=(N, 3, 3)), 5.0, 250.0)


def _roi_phase_scrambled(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = FITZ_PROFILES[int(rng.integers(1, 7))][0] * rng.uniform(0.92, 1.08, size=(3, 1))
    bpm = float(rng.uniform(60.0, 150.0))
    rel = float(rng.uniform(0.005, 0.009))
    phi0 = float(rng.uniform(0.0, TAU))
    phases = [phi0, phi0 + TAU / 3.0 + float(rng.uniform(-0.25, 0.25)), phi0 + 2.0 * TAU / 3.0 + float(rng.uniform(-0.25, 0.25))]
    out = np.empty((N, 3, 3), dtype=np.float64)
    for r in range(3):
        wr = np.sin(TAU * bpm * GRID / 60.0 + phases[r])
        out[:, r, :] = base[r][None, :] * (1.0 + rel * U_BVP[None, :] * wr[:, None])
    return np.clip(out + rng.normal(0.0, 0.15, size=(N, 3, 3)), 5.0, 250.0)


def _clean_face(seed: int, scenario: str = "still", fitz: int | None = None) -> tuple[np.ndarray, float]:
    rng = np.random.default_rng(seed)
    if fitz is None:
        fitz = (seed % 6) + 1
    base, mel = FITZ_PROFILES[fitz]
    offset = np.array([[3.5, 2.0, 1.5], [-1.5, -1.0, -0.5], [-2.0, -1.0, -1.0]]) * (base / np.array([165.0, 122.0, 95.0]))
    pulse_vec = np.array([0.12 / 165.0, 0.55 / 122.0, 0.08 / 95.0]) * mel
    breath = float(rng.uniform(0.20, 0.33))
    strength = float(rng.uniform(0.55, 1.00))
    sensor = float(rng.uniform(0.14, 0.24)) if fitz >= 5 else float(rng.uniform(0.25, 0.45))
    shared = float(rng.uniform(0.001, 0.002)) * mel
    own = float(rng.uniform(0.0008, 0.0018)) * mel
    room = _ar1(rng, N, 4.0, 0.005)
    light = np.stack([room + _ar1(rng, N, 3.0, 0.0035) for _ in range(3)], axis=1)
    warm = np.zeros((N, 3), dtype=np.float64)
    green = np.zeros((N, 3), dtype=np.float64)
    angle = float(rng.uniform(0.0, math.pi))
    com = _ar1(rng, N, 0.3, shared)
    for r in range(3):
        ow = _ar1(rng, N, 0.3, own)
        a2 = angle + float(rng.uniform(-0.6, 0.6))
        warm[:, r] = com * math.cos(angle) + ow * math.cos(a2)
        green[:, r] = com * math.sin(angle) + ow * math.sin(a2)
    if scenario == "breathing":
        size = float(rng.uniform(0.01, 0.025))
        sec = float(rng.uniform(0.35, 0.60))
        pA, pB, ang = rng.uniform(0.0, TAU, 3)
        ch = np.sin(TAU * breath * GRID + pA) + sec * np.sin(2.0 * TAU * breath * GRID + pB)
        for r in range(3):
            k = size * float(rng.uniform(0.4, 1.0))
            light[:, r] += k * ch
            warm[:, r] += 0.12 * k * ch * math.cos(ang)
            green[:, r] += 0.12 * k * ch * math.sin(ang)
    rates_list = (58, 66, 74, 82, 92, 104)
    bpm0 = rates_list[int(rng.integers(0, len(rates_list)))] + float(rng.uniform(-2.0, 2.0))
    wander = 2.0 if scenario == "restless" else 1.0
    fast = wander * float(rng.uniform(1.0, 4.0))
    slow = wander * float(rng.uniform(1.0, 3.0))
    pA, pB, hA, hB = rng.uniform(0.0, TAU, 4)
    sec_h = float(rng.uniform(0.15, 0.35))
    thd_h = float(rng.uniform(0.03, 0.10))
    rates = bpm0 + fast * np.sin(TAU * breath * GRID + pA) + slow * np.sin(TAU * 0.095 * GRID + pB)
    ph = float(rng.uniform(0.0, TAU)) + np.cumsum(TAU * rates / (60.0 * FS))
    wave = np.sin(ph) + sec_h * np.sin(2.0 * ph + hA) + thd_h * np.sin(3.0 * ph + hB)
    bscale = strength * rng.uniform(0.90, 1.15, size=(1, 3, 1))
    kw = np.array([1.0, 0.0, -1.0])[None, None, :]
    kg = np.array([-0.5, 1.0, -0.5])[None, None, :]
    v = 1.0 + light[:, :, None] + kw * warm[:, :, None] + kg * green[:, :, None] + bscale * pulse_vec[None, None, :] * wave[:, None, None]
    rgb = np.clip((base[None, :] + offset)[None, :, :] * v + rng.normal(0.0, sensor, size=(N, 3, 3)), 1.0, 254.0)
    return rgb, float(rates.mean())


def _controls_fixture(seed: int, kind) -> np.ndarray:
    rng = np.random.default_rng(seed)
    rgb = np.zeros((N, 3, 3), dtype=np.float64) + np.array([165.0, 122.0, 95.0])
    if kind == "flat":
        return rgb
    noise = rng.normal(size=rgb.shape)
    if kind == "shared":
        noise = 0.8 * noise[:, :1, :] + 0.2 * noise
    elif kind == "smooth":
        noise = np.stack(
            [np.convolve(v, np.ones(9) / 3.0, "same") for v in noise.reshape(N, 9).T],
            axis=1,
        ).reshape(rgb.shape)
    elif isinstance(kind, int):
        pulse = np.sin(TAU * (kind / 60.0) * GRID + float(rng.uniform(0.0, TAU)))
        rgb += pulse[:, None, None] * np.array([0.12, 0.55, 0.08])
    return np.clip(rgb + 0.25 * noise, 0.0, 255.0)


class MacPOSNoiseGuardTests(unittest.TestCase):
    """Regression suite for hardened Mac POS estimator (`estimate_pos` / `POSDecoder`)."""

    def test_pure_noise_with_slow_sway_zero_false_accepts(self) -> None:
        fa = 0
        seen_reasons = set()
        for seed in range(210000, 210200):
            row, scores = signal.estimate_pos(_s09_pure_noise(seed))
            self.assertEqual(scores.shape, (len(signal.BPM),))
            if row["bpm"] is not None:
                fa += 1
            else:
                seen_reasons.update(row["reasons"])
        self.assertEqual(fa, 0, f"Pure-noise S09 leaked {fa}/200 windows")
        self.assertTrue(seen_reasons.issubset(QUALITY_ABSTENTION_CAUSES))
        self.assertTrue(seen_reasons.issubset(COMPARISON_REASONS))

    def test_smoothed_shared_and_colored_ar2_noise_rejected(self) -> None:
        for mix in (0.30, 0.50, 0.60):
            fa = sum(
                signal.estimate_pos(_smix_noise(211000 + int(mix * 1000) + s, mix))[0]["bpm"] is not None
                for s in range(60)
            )
            self.assertEqual(fa, 0, f"smix{int(mix * 100)} leaked {fa}/60")

        ar2_shared_fa = sum(
            signal.estimate_pos(_ar2_colored_noise(212000 + s, shared_weight=0.8))[0]["bpm"] is not None
            for s in range(80)
        )
        ar2_indep_fa = sum(
            signal.estimate_pos(_ar2_colored_noise(212500 + s, shared_weight=0.5))[0]["bpm"] is not None
            for s in range(80)
        )
        self.assertLessEqual(ar2_shared_fa, 1, f"ar2_shared leaked {ar2_shared_fa}/80")
        self.assertLessEqual(ar2_indep_fa, 1, f"ar2_indep leaked {ar2_indep_fa}/80")

    def test_periodic_illumination_flicker_and_phase_decoys_rejected(self) -> None:
        illum_fa = sum(signal.estimate_pos(_periodic_illum(213000 + s))[0]["bpm"] is not None for s in range(80))
        red_fa = sum(signal.estimate_pos(_red_flicker(213500 + s))[0]["bpm"] is not None for s in range(80))
        edge_fa = sum(signal.estimate_pos(_edge_localized_flicker(214000 + s))[0]["bpm"] is not None for s in range(80))
        scramble_fa = sum(signal.estimate_pos(_roi_phase_scrambled(214500 + s))[0]["bpm"] is not None for s in range(80))
        jump_fa = sum(signal.estimate_pos(_phase_jump_bvp(215000 + s))[0]["bpm"] is not None for s in range(80))

        self.assertEqual(illum_fa, 0, f"periodic_illum leaked {illum_fa}/80")
        self.assertEqual(red_fa, 0, f"red_flicker leaked {red_fa}/80")
        self.assertEqual(edge_fa, 0, f"edge_localized_flicker leaked {edge_fa}/80")
        self.assertEqual(scramble_fa, 0, f"roi_phase_scrambled leaked {scramble_fa}/80")
        self.assertLessEqual(jump_fa, 2, f"phase_jump_bvp leaked {jump_fa}/80")

    def test_controls_fixtures_and_oob_rates(self) -> None:
        for neg in ("flat", "white", "smooth", "shared", 36, 39, 186):
            fa = sum(
                signal.estimate_pos(_controls_fixture(216000 + s, neg))[0]["bpm"] is not None
                for s in range(30)
            )
            self.assertEqual(fa, 0, f"controls.{neg} leaked {fa}/30")

        for rate in (60, 90, 120):
            errs = []
            for s in range(30):
                row, _ = signal.estimate_pos(_controls_fixture(216500 + s, rate))
                self.assertIsNotNone(row["bpm"], f"controls.{rate} seed={s} unexpectedly rejected: {row}")
                errs.append(abs(row["bpm"] - rate))
            self.assertLessEqual(float(np.mean(errs)), 0.5)

    def test_bounds_non_finite_awb_and_zero_warnings(self) -> None:
        valid = _controls_fixture(42, 90)
        self.assertEqual(signal.estimate_pos(valid)[0]["bpm"], 90)

        neg_val = valid.copy()
        neg_val[120, 1, 1] = -0.01
        over_255 = valid.copy()
        over_255[300, 2, 0] = 255.01
        nan_arr = valid.copy()
        nan_arr[10, 0, 2] = np.nan
        inf_arr = valid.copy()
        inf_arr[10, 0, 2] = np.inf
        awb_step = valid.copy()
        awb_step[300:, :, 0] = np.clip(awb_step[300:, :, 0] * 1.12, 0.0, 255.0)
        awb_step[300:, :, 2] = np.clip(awb_step[300:, :, 2] * 0.88, 0.0, 255.0)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            for bad in (neg_val, over_255, nan_arr, inf_arr, np.zeros((10, 3, 3))):
                row, scores = signal.estimate_pos(bad)
                self.assertIsNone(row["bpm"])
                self.assertEqual(row["reasons"], ["non_finite_input"])
                self.assertTrue(np.isnan(scores).all())
            for edge in (np.zeros((N, 3, 3)), np.full((N, 3, 3), 255.0)):
                row, _ = signal.estimate_pos(edge)
                self.assertIsNone(row["bpm"])
                self.assertEqual(row["reasons"], ["flat"])
            row_awb, _ = signal.estimate_pos(awb_step)
            self.assertIsNone(row_awb["bpm"])
            self.assertEqual(row_awb["reasons"], ["awb_step"])
            self.assertEqual(caught, [], f"Unexpected RuntimeWarnings: {caught}")

    def test_clean_faces_fitzpatrick_I_to_VI_and_s01_yield(self) -> None:
        # S01 clean light face with 0.25% slow sway (previously 0/200 due to common > 0.90)
        s01_acc = 0
        s01_errs = []
        for s in range(217000, 217060):
            rgb, tbpm = _s01_clean_light(s)
            row, _ = signal.estimate_pos(rgb)
            if row["bpm"] is not None:
                s01_acc += 1
                s01_errs.append(abs(row["bpm"] - tbpm))
        self.assertGreaterEqual(s01_acc / 60.0, 0.95)
        self.assertLessEqual(float(np.mean(s01_errs)), 0.8)

        # Fitzpatrick I-VI across still, breathing, restless (n=120 per scenario)
        agg_acc = s01_acc
        agg_n = 60
        for scen, base_seed, min_yield in (
            ("still", 217200, 0.85),
            ("breathing", 217400, 0.72),
            ("restless", 217600, 0.68),
        ):
            acc = 0
            over10 = 0
            errs = []
            for s in range(120):
                rgb, tbpm = _clean_face(base_seed + s, scen, (s % 6) + 1)
                row, _ = signal.estimate_pos(rgb)
                if row["bpm"] is not None:
                    acc += 1
                    err = abs(row["bpm"] - tbpm)
                    errs.append(err)
                    if err > 10.0:
                        over10 += 1
            agg_acc += acc
            agg_n += 120
            self.assertGreaterEqual(acc / 120.0, min_yield, f"{scen} Fitz I-VI yield {acc}/120 < {min_yield:.0%}")
            self.assertLessEqual(float(np.mean(errs)), 1.0, f"{scen} Fitz I-VI MAE > 1.0 BPM")
            self.assertEqual(over10, 0, f"{scen} Fitz I-VI had {over10} errors > 10 BPM")
        self.assertGreaterEqual(agg_acc / agg_n, 0.80, f"Aggregate Fitz I-VI + S01 yield {agg_acc}/{agg_n} < 80%")

    def test_pos_decoder_streaming_and_v04_gate_isolation(self) -> None:
        # POSDecoder delegates directly to estimate_pos and preserves streaming behavior.
        dec = POSDecoder()
        dec.detector = FixedFace()
        for i, frame in enumerate(synthetic_frames(90)):
            res = dec.push(frame, i / FS)
        self.assertEqual(res["bpm"], 90)
        self.assertEqual(res["status"], "accepted")

        dec.reset()
        dec.detector = FixedFace()
        for i, frame in enumerate(synthetic_frames("flat")):
            res_flat = dec.push(frame, 100.0 + i / FS)
        self.assertIsNone(res_flat["bpm"])
        self.assertEqual(res_flat["status"], "frozen")

        # PulseDecoder's frozen v0.4 constants remain untouched.
        self.assertEqual(signal.BASE_GATES, (0.005, 0.4, 0.012, 0.12, 0.04, 63, 0.12))
        self.assertEqual(signal.GATES, (0.12, 0.025, 0.15, 0.03))


if __name__ == "__main__":
    unittest.main()
