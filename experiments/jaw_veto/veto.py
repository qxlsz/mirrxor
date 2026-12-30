"""Pure-stdlib microphone-free jaw-kinematics spectral veto (P0) and
conditional upper-forehead + glabella fallback (P1).

Strict contracts:
- Python 3.9+ standard library ONLY (zero third-party imports).
- Strictly microphone-free: consumes ONLY 30 fps facial ROI RGB traces and
  30 fps landmark-derived kinematic scalars.
- Exact 1 BPM frequency grid (N_dft = 1800 at 30 Hz, bin k = k BPM) matching
  macpulse/features.py cardiac passband 42..180 BPM (0.70..3.00 Hz).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from operator import mul
import statistics
from typing import Dict, List, Optional, Sequence, Tuple

FPS = 30.0
WINDOW_FRAMES = 600  # 20.0 s at 30 fps
HALF_FRAMES = 300    # 10.0 s split-half
N_DFT = 1800         # 30 Hz / 1800 * 60 = 1.0 BPM exact per bin
POS_WIN = 48         # 1.6 s temporal normalization window at 30 Hz

BPM_MIN = 42
BPM_MAX = 180
BPM_SEARCH_LO = 30
BPM_SEARCH_HI = 210
KIN_BPM_LO = 38      # 42 - 4 BPM lobe margin
KIN_BPM_HI = 184     # 180 + 4 BPM lobe margin
CHEW_BPM_LO = 51     # 0.85 Hz (covers Po et al. 0.94-2.17 Hz habitual chewing)
CHEW_BPM_HI = 138    # 2.30 Hz

ROI_NAMES = ("glabella", "medial_forehead", "left_malar", "right_malar")
UPPER_ROIS = ("glabella", "medial_forehead")
CHEEK_ROIS = ("left_malar", "right_malar")

POLICIES = (
    "legacy_3roi_pos",
    "always_forehead_only",
    "jaw_veto_only",
    "unguarded_forehead_fallback",
    "p0_p1_guarded",
)


@dataclass(frozen=True)
class ROIWindow:
    """20.0 s (600-frame) 30 fps mean RGB traces for the four anatomical skin ROIs."""

    glabella: Tuple[Tuple[float, float, float], ...]
    medial_forehead: Tuple[Tuple[float, float, float], ...]
    left_malar: Tuple[Tuple[float, float, float], ...]
    right_malar: Tuple[Tuple[float, float, float], ...]

    def by_name(self, name: str) -> Tuple[Tuple[float, float, float], ...]:
        return getattr(self, name)


@dataclass(frozen=True)
class KinematicsWindow:
    """Strictly microphone-free 30 fps landmark kinematics over 20.0 s (600 frames)."""

    d_jaw: Tuple[float, ...]               # ||p_chin - p_nasion|| / d_IOD
    mar: Tuple[float, ...]                 # Mouth Aspect Ratio (inner height / width)
    lip_strain: Tuple[float, ...]          # AU12 inter-commissure pull / cheek raise proxy
    brow_height: Tuple[float, ...]         # AU1/AU2/AU4 brow-to-eye vertical distance
    yaw_deg: Tuple[float, ...]             # 3D head yaw (degrees)
    pitch_deg: Tuple[float, ...]           # 3D head pitch (degrees)
    forehead_skin_frac: Tuple[float, ...]  # Visible skin fraction in glabella + medial forehead
    cheek_skin_frac: Tuple[float, ...]     # Visible skin fraction in malar cheeks


@dataclass(frozen=True)
class VetoResult:
    """Decision output for one 20 s window under a given policy."""

    policy: str
    accepted: bool
    bpm: Optional[int]
    mode: str  # "legacy_3roi", "full_4roi", "upper_forehead_fallback", "vetoed"
    reasons: Tuple[str, ...] = field(default_factory=tuple)
    diagnostics: Dict[str, float] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Precomputed Hann windows and exact N_DFT = 1800 cosine/sine tables
# ---------------------------------------------------------------------------

def _make_hann(n: int) -> Tuple[float, ...]:
    if n <= 1:
        return (1.0,) * n
    two_pi = 2.0 * math.pi
    denom = float(n - 1)
    return tuple(0.5 - 0.5 * math.cos(two_pi * i / denom) for i in range(n))


_HANN_600 = _make_hann(WINDOW_FRAMES)
_HANN_200 = _make_hann(200)   # 3x decimated (10 Hz, N_dft = 600 -> exact 1 BPM/bin)
_HANN_100 = _make_hann(100)   # 3x decimated half-window (10 Hz, N_dft = 600 -> exact 1 BPM/bin)
_HANN_300 = _make_hann(300)   # 2x decimated (15 Hz, N_dft = 900 -> exact 1 BPM/bin)
_HANN_600_E = sum(w * w for w in _HANN_600)
_HANN_300_E = sum(w * w for w in _HANN_300)
_PARSEVAL_300 = 0.5 * 900 * _HANN_300_E


def _make_dft_basis(n: int, n_dft: int, k_lo: int, k_hi: int) -> Tuple[Dict[int, Tuple[float, ...]], Dict[int, Tuple[float, ...]]]:
    cos_tbl: Dict[int, Tuple[float, ...]] = {}
    sin_tbl: Dict[int, Tuple[float, ...]] = {}
    base = 2.0 * math.pi / float(n_dft)
    for k in range(k_lo, k_hi + 1):
        w = base * k
        cos_tbl[k] = tuple(math.cos(w * i) for i in range(n))
        sin_tbl[k] = tuple(-math.sin(w * i) for i in range(n))
    return cos_tbl, sin_tbl


# Exact 1 BPM tables:
# - 10 Hz (decim=3, N_dft=600) for bandlimited rPPG (Nyquist = 5.0 Hz = 300 BPM)
# - 15 Hz (decim=2, N_dft=900) for kinematics (Nyquist = 7.5 Hz = 450 BPM, zero speech aliasing)
_COS_200, _SIN_200 = _make_dft_basis(200, 600, BPM_SEARCH_LO, BPM_SEARCH_HI)
_COS_100, _SIN_100 = _make_dft_basis(100, 600, BPM_MIN, BPM_MAX)
_COS_300, _SIN_300 = _make_dft_basis(300, 900, KIN_BPM_LO, KIN_BPM_HI)

# Exact 2-point & 3-point anti-alias box-average inverse gain per BPM bin
_INV_GAIN2 = {
    k: 1.0 / max(0.5, math.cos(math.pi * k / float(N_DFT)))
    for k in range(KIN_BPM_LO, KIN_BPM_HI + 1)
}
_INV_GAIN3 = {
    k: 3.0 / max(1.5, 1.0 + 2.0 * math.cos(2.0 * math.pi * k / float(N_DFT)))
    for k in range(BPM_SEARCH_LO, BPM_SEARCH_HI + 1)
}


# ---------------------------------------------------------------------------
# Core pure-stdlib math & DSP primitives
# ---------------------------------------------------------------------------

def _all_finite_1d(seq: Sequence[float]) -> bool:
    for v in seq:
        if not math.isfinite(v):
            return False
    return True


def _all_finite_rgb(seq: Sequence[Tuple[float, float, float]]) -> bool:
    for r, g, b in seq:
        if not (math.isfinite(r) and math.isfinite(g) and math.isfinite(b)):
            return False
    return True


def _percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile for q in [0, 100]."""
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    idx = (q / 100.0) * (len(s) - 1)
    lo = int(math.floor(idx))
    hi = min(len(s) - 1, lo + 1)
    frac = idx - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def _linear_detrend(seq: Sequence[float]) -> List[float]:
    """Remove DC offset and linear drift from a 1D signal."""
    n = len(seq)
    if n <= 1:
        return [0.0] * n
    mean_x = 0.5 * (n - 1)
    mean_y = sum(seq) / n
    # sum_{i=0}^{n-1} (i - mean_x)^2 = n * (n^2 - 1) / 12
    denom = n * (n * n - 1) / 12.0
    cov = 0.0
    for i, y in enumerate(seq):
        cov += (i - mean_x) * (y - mean_y)
    slope = cov / denom if denom > 0.0 else 0.0
    intercept = mean_y - slope * mean_x
    return [y - (intercept + slope * i) for i, y in enumerate(seq)]


def _rms(seq: Sequence[float]) -> float:
    if not seq:
        return 0.0
    return math.sqrt(sum(v * v for v in seq) / len(seq))


def _box_smooth_rgb_5(rgb: Sequence[Tuple[float, float, float]]) -> List[Tuple[float, float, float]]:
    """5-frame reflect-padded box filter matching macpulse/features.py."""
    n = len(rgb)
    if n < 3:
        return list(rgb)
    # Reflect pad by 2 on both sides (matching np.pad(..., 2, mode='reflect'))
    padded = [rgb[2], rgb[1]] + list(rgb) + [rgb[-2], rgb[-3]]
    out: List[Tuple[float, float, float]] = []
    inv5 = 0.2
    for i in range(n):
        p0, p1, p2, p3, p4 = padded[i], padded[i + 1], padded[i + 2], padded[i + 3], padded[i + 4]
        out.append((
            (p0[0] + p1[0] + p2[0] + p3[0] + p4[0]) * inv5,
            (p0[1] + p1[1] + p2[1] + p3[1] + p4[1]) * inv5,
            (p0[2] + p1[2] + p2[2] + p3[2] + p4[2]) * inv5,
        ))
    return out


def _winsorize_mad(seq: Sequence[float]) -> List[float]:
    """Clip outliers at 5 * median(|x|) + 1e-8 matching macpulse/features.py."""
    if not seq:
        return []
    abs_vals = [abs(v) for v in seq]
    limit = 5.0 * statistics.median(abs_vals) + 1e-8
    neg_limit = -limit
    return [limit if v > limit else (neg_limit if v < neg_limit else v) for v in seq]


def pos_trace(rgb: Sequence[Tuple[float, float, float]], win: int = POS_WIN) -> List[float]:
    """O(N) prefix-sum implementation of Wang et al. (2017) POS overlap-add.

    Mathematically equivalent to macpulse/features.py `pos(rgb)` (1.6 s temporal
    normalization and overlap-add at 30 Hz), running ~40x faster in pure Python.
    """
    n = len(rgb)
    if n < win:
        return [0.0] * n

    rs = [p[0] for p in rgb]
    gs = [p[1] for p in rgb]
    bs = [p[2] for p in rgb]

    # Prefix sums for O(1) window means and second moments
    pr = [0.0] * (n + 1)
    pg = [0.0] * (n + 1)
    pb = [0.0] * (n + 1)
    prr = [0.0] * (n + 1)
    pgg = [0.0] * (n + 1)
    pbb = [0.0] * (n + 1)
    prg = [0.0] * (n + 1)
    prb = [0.0] * (n + 1)
    pgb = [0.0] * (n + 1)

    sr = sg = sb = srr = sgg = sbb = srg = srb = sgb = 0.0
    for i in range(n):
        r, g, b = rs[i], gs[i], bs[i]
        sr += r
        sg += g
        sb += b
        srr += r * r
        sgg += g * g
        sbb += b * b
        srg += r * g
        srb += r * b
        sgb += g * b
        i1 = i + 1
        pr[i1] = sr
        pg[i1] = sg
        pb[i1] = sb
        prr[i1] = srr
        pgg[i1] = sgg
        pbb[i1] = sbb
        prg[i1] = srg
        prb[i1] = srb
        pgb[i1] = sgb

    n_win = n - win + 1
    inv_w = 1.0 / float(win)

    # Coefficients for overlap-add:
    # pulse_t[i] = cg[t]*g[i] + cb[t]*b[i] + cr[t]*r[i] + c0[t]
    pcg = [0.0] * (n_win + 1)
    pcb = [0.0] * (n_win + 1)
    pcr = [0.0] * (n_win + 1)
    pc0 = [0.0] * (n_win + 1)

    scg = scb = scr = sc0 = 0.0
    for t in range(n_win):
        e = t + win
        mr_raw = (pr[e] - pr[t]) * inv_w
        mg_raw = (pg[e] - pg[t]) * inv_w
        mb_raw = (pb[e] - pb[t]) * inv_w

        mr = mr_raw if mr_raw > 1.0 else 1.0
        mg = mg_raw if mg_raw > 1.0 else 1.0
        mb = mb_raw if mb_raw > 1.0 else 1.0

        imr = 1.0 / mr
        img = 1.0 / mg
        imb = 1.0 / mb

        err = (prr[e] - prr[t]) * inv_w * imr * imr
        egg = (pgg[e] - pgg[t]) * inv_w * img * img
        ebb = (pbb[e] - pbb[t]) * inv_w * imb * imb
        erg = (prg[e] - prg[t]) * inv_w * imr * img
        erb = (prb[e] - prb[t]) * inv_w * imr * imb
        egb = (pgb[e] - pgb[t]) * inv_w * img * imb

        er = mr_raw * imr
        eg = mg_raw * img
        eb = mb_raw * imb

        ms = eg - eb
        md = eg + eb - 2.0 * er

        es2 = egg + ebb - 2.0 * egb
        ed2 = egg + ebb + 4.0 * err + 2.0 * egb - 4.0 * erg - 4.0 * erb

        vs = es2 - ms * ms
        vd = ed2 - md * md
        std_s = math.sqrt(vs) if vs > 0.0 else 0.0
        std_d = math.sqrt(vd) if vd > 0.0 else 0.0
        alpha = std_s / (std_d if std_d > 1e-9 else 1e-9)

        cg = (1.0 + alpha) * img
        cb = (alpha - 1.0) * imb
        cr = (-2.0 * alpha) * imr
        c0 = -(ms + alpha * md)

        scg += cg
        scb += cb
        scr += cr
        sc0 += c0
        t1 = t + 1
        pcg[t1] = scg
        pcb[t1] = scb
        pcr[t1] = scr
        pc0[t1] = sc0

    out = [0.0] * n
    for i in range(n):
        t_lo = i - win + 1
        if t_lo < 0:
            t_lo = 0
        t_hi = i + 1
        if t_hi > n_win:
            t_hi = n_win
        cg_sum = pcg[t_hi] - pcg[t_lo]
        cb_sum = pcb[t_hi] - pcb[t_lo]
        cr_sum = pcr[t_hi] - pcr[t_lo]
        c0_sum = pc0[t_hi] - pc0[t_lo]
        out[i] = (cg_sum * gs[i] + cb_sum * bs[i] + cr_sum * rs[i] + c0_sum) * inv_w

    return out


def _box_smooth_1d_5(seq: Sequence[float]) -> List[float]:
    n = len(seq)
    if n < 3:
        return list(seq)
    padded = [seq[2], seq[1]] + list(seq) + [seq[-2], seq[-3]]
    inv5 = 0.2
    return [
        (padded[i] + padded[i + 1] + padded[i + 2] + padded[i + 3] + padded[i + 4]) * inv5
        for i in range(n)
    ]


def dft_1bpm_600(
    seq: Sequence[float],
    k_lo: int = BPM_SEARCH_LO,
    k_hi: int = BPM_SEARCH_HI,
    detrend: bool = False,
) -> Tuple[Dict[int, complex], Dict[int, float], float]:
    """Exact 1 BPM Hann-windowed DFT for 20.0 s (600-frame) rPPG traces (3x box-decimated to 10 Hz, N_dft=600)."""
    if detrend:
        centered = _linear_detrend(seq)
    else:
        mean_v = sum(seq) / len(seq)
        centered = [v - mean_v for v in seq]
    # 3-frame block average -> 200 samples at 10 Hz (Nyquist = 5.0 Hz = 300 BPM > 210 BPM)
    inv3 = 1.0 / 3.0
    dec = [(centered[i] + centered[i + 1] + centered[i + 2]) * inv3 for i in range(0, WINDOW_FRAMES, 3)]
    windowed = list(map(mul, dec, _HANN_200))
    total_e = 0.5 * 600.0 * sum(map(mul, windowed, windowed))

    comp: Dict[int, complex] = {}
    pwr: Dict[int, float] = {}
    cos_t = _COS_200
    sin_t = _SIN_200
    ig = _INV_GAIN3
    for k in range(k_lo, k_hi + 1):
        g = ig[k]
        re = sum(map(mul, windowed, cos_t[k])) * g
        im = sum(map(mul, windowed, sin_t[k])) * g
        comp[k] = complex(re, im)
        pwr[k] = re * re + im * im
    return comp, pwr, total_e


def _dft_1bpm_kinematics(
    det: Sequence[float],
    k_lo: int = KIN_BPM_LO,
    k_hi: int = KIN_BPM_HI,
) -> Tuple[Dict[int, float], float]:
    """Exact 1 BPM Hann-windowed PSD for 20.0 s kinematic traces (2x box-decimated to 15 Hz, N_dft=900)."""
    # Exact full-band Parseval energy at 30 Hz (captures 3-6 Hz speech syllables too!)
    w600 = list(map(mul, det, _HANN_600))
    rms_full_sq = sum(map(mul, w600, w600)) / _HANN_600_E
    total_e_equiv = _PARSEVAL_300 * rms_full_sq

    # 2-frame block average -> 300 samples at 15 Hz (Nyquist = 7.5 Hz, zero speech aliasing)
    dec = [(det[i] + det[i + 1]) * 0.5 for i in range(0, WINDOW_FRAMES, 2)]
    windowed = list(map(mul, dec, _HANN_300))

    pwr: Dict[int, float] = {}
    cos_t = _COS_300
    sin_t = _SIN_300
    ig = _INV_GAIN2
    for k in range(k_lo, k_hi + 1):
        g = ig[k]
        re = sum(map(mul, windowed, cos_t[k])) * g
        im = sum(map(mul, windowed, sin_t[k])) * g
        pwr[k] = re * re + im * im
    return pwr, total_e_equiv


def power_1bpm_300(seq: Sequence[float]) -> Dict[int, float]:
    """Exact 1 BPM Hann-windowed power on 10 s half-window (3x box-decimated to 10 Hz, N_dft=600)."""
    mean_v = sum(seq) / len(seq)
    centered = [v - mean_v for v in seq]
    inv3 = 1.0 / 3.0
    dec = [(centered[i] + centered[i + 1] + centered[i + 2]) * inv3 for i in range(0, HALF_FRAMES, 3)]
    windowed = list(map(mul, dec, _HANN_100))
    pwr: Dict[int, float] = {}
    cos_t = _COS_100
    sin_t = _SIN_100
    ig = _INV_GAIN3
    for k in range(BPM_MIN, BPM_MAX + 1):
        g = ig[k]
        re = sum(map(mul, windowed, cos_t[k])) * g
        im = sum(map(mul, windowed, sin_t[k])) * g
        pwr[k] = re * re + im * im
    return pwr


def _normalize_cardiac(pwr: Dict[int, float]) -> Dict[int, float]:
    denom = sum(pwr[b] for b in range(BPM_MIN, BPM_MAX + 1))
    if denom < 1e-15:
        denom = 1e-15
    inv = 1.0 / denom
    return {b: pwr[b] * inv for b in range(BPM_MIN, BPM_MAX + 1)}


def _pool_rgb(rois: Sequence[Sequence[Tuple[float, float, float]]]) -> List[Tuple[float, float, float]]:
    m = len(rois)
    inv_m = 1.0 / float(m)
    n = len(rois[0])
    out: List[Tuple[float, float, float]] = []
    for i in range(n):
        sr = sg = sb = 0.0
        for r_seq in rois:
            p = r_seq[i]
            sr += p[0]
            sg += p[1]
            sb += p[2]
        out.append((sr * inv_m, sg * inv_m, sb * inv_m))
    return out


def _common_mode_ratio(rois: Sequence[Sequence[Tuple[float, float, float]]]) -> float:
    """Common-mode RGB variance fraction across ROIs matching macpulse/features.py."""
    m = len(rois)
    n = len(rois[0])
    inv_n = 1.0 / float(n)
    inv_m = 1.0 / float(m)
    inv_nm = 1.0 / float(n * m)

    max_common = 0.0
    for c in range(3):
        cols: List[List[float]] = []
        total_sq = 0.0
        for r_seq in rois:
            vals = [p[c] for p in r_seq]
            mean_c = sum(vals) * inv_n
            centered = [v - mean_c for v in vals]
            total_sq += sum(map(mul, centered, centered))
            cols.append(centered)
        if m == 2:
            c0, c1 = cols[0], cols[1]
            mean_sq = sum((a + b) * (a + b) for a, b in zip(c0, c1)) * (inv_m * inv_m)
        elif m == 3:
            c0, c1, c2 = cols[0], cols[1], cols[2]
            mean_sq = sum((a + b + d) * (a + b + d) for a, b, d in zip(c0, c1, c2)) * (inv_m * inv_m)
        elif m == 4:
            c0, c1, c2, c3 = cols[0], cols[1], cols[2], cols[3]
            mean_sq = sum((a + b + d + e) * (a + b + d + e) for a, b, d, e in zip(c0, c1, c2, c3)) * (inv_m * inv_m)
        else:
            mean_sq = sum((sum(col[i] for col in cols) * inv_m) ** 2 for i in range(n))
        ratio = (mean_sq * inv_n) / max(1e-12, total_sq * inv_nm)
        if ratio > max_common:
            max_common = ratio
    return max_common


# ---------------------------------------------------------------------------
# Precomputed signal & kinematic bundles (computed once per trial for speed)
# ---------------------------------------------------------------------------

@dataclass
class _ROISpectralSummary:
    bpm_cand: int
    amp: float
    common: float
    peak_phase: float
    support: float
    mass: float
    margin: float
    outside_band: bool
    peak_score: float


@dataclass
class _KinematicSummary:
    jaw_rms: float
    jaw_cardiac_rms: float
    jaw_chew_conc: float
    jaw_chew_prom: float
    jaw_chew_bpm: int
    jaw_peak_bpm: int
    jaw_peak_conc: float
    jaw_peak_prom: float
    jaw_pwr: Dict[int, float]
    jaw_total_e: float
    jaw_med_cardiac: float

    mar_rms: float
    mar_cardiac_rms: float
    mar_chew_conc: float
    mar_chew_prom: float
    mar_chew_bpm: int
    mar_peak_bpm: int
    mar_peak_conc: float
    mar_peak_prom: float
    mar_pwr: Dict[int, float]
    mar_total_e: float
    mar_med_cardiac: float

    lip_strain_rms: float
    lip_strain_mean_abs: float

    brow_rms: float
    brow_cardiac_rms: float
    brow_p95_dev: float

    yaw_p90_abs: float
    pitch_p90_abs: float
    ang_vel_p90: float
    pose_cardiac_rms: float
    pose_peak_bpm: int
    pose_peak_conc: float
    pose_peak_prom: float
    pitch_pwr: Dict[int, float]
    pitch_total_e: float
    pitch_med_cardiac: float
    yaw_pwr: Dict[int, float]
    yaw_total_e: float
    yaw_med_cardiac: float

    forehead_skin_p10: float
    cheek_skin_p10: float
    cheek_vs_forehead_ratio: float


def _analyze_kinematic_spectrum(
    seq: Sequence[float],
    fast_10hz: bool = False,
) -> Tuple[float, float, float, float, int, int, float, float, Dict[int, float], float, float]:
    """Compute detrended RMS, cardiac-band RMS, chewing/cardiac concentration & prominence."""
    det = _linear_detrend(seq)
    full_rms = _rms(det)
    if fast_10hz:
        # 10 Hz (decim=3, N_dft=600) exact 1 BPM grid for slow head-pose/brow kinematics (< 4 Hz)
        w600 = list(map(mul, det, _HANN_600))
        rms_full_sq = sum(map(mul, w600, w600)) / _HANN_600_E
        parseval_200 = 0.5 * 600.0 * sum(w * w for w in _HANN_200)
        total_e = parseval_200 * rms_full_sq
        _, pwr, _ = dft_1bpm_600(det, KIN_BPM_LO, KIN_BPM_HI, detrend=False)
        cardiac_e = sum(pwr[b] for b in range(BPM_MIN, BPM_MAX + 1))
        cardiac_rms = math.sqrt(cardiac_e / parseval_200) if cardiac_e > 0.0 else 0.0
    else:
        pwr, total_e = _dft_1bpm_kinematics(det, KIN_BPM_LO, KIN_BPM_HI)
        cardiac_e = sum(pwr[b] for b in range(BPM_MIN, BPM_MAX + 1))
        cardiac_rms = math.sqrt(cardiac_e / _PARSEVAL_300) if cardiac_e > 0.0 else 0.0

    cardiac_vals = [pwr[b] for b in range(BPM_MIN, BPM_MAX + 1)]
    med_cardiac = max(1e-15, statistics.median(cardiac_vals))
    denom_e = max(1e-15, total_e)

    def _best_in_range(lo: int, hi: int, require_local_max: bool = False) -> Tuple[int, float, float]:
        best_b = -1
        best_v = -1.0
        for b in range(lo, hi + 1):
            v = pwr[b]
            if require_local_max:
                if v < pwr.get(b - 1, 0.0) or v < pwr.get(b + 1, 0.0):
                    continue
            if v > best_v:
                best_v = v
                best_b = b
        if best_b < 0:
            return lo, 0.0, 0.0
        lobe_e = sum(pwr[k] for k in range(max(KIN_BPM_LO, best_b - 4), min(KIN_BPM_HI, best_b + 4) + 1))
        conc = lobe_e / denom_e
        peak_mean = sum(pwr[k] for k in range(max(BPM_MIN, best_b - 2), min(BPM_MAX, best_b + 2) + 1)) / 5.0
        prom = peak_mean / med_cardiac
        return best_b, conc, prom

    chew_bpm, chew_conc, chew_prom = _best_in_range(CHEW_BPM_LO, CHEW_BPM_HI, require_local_max=True)
    peak_bpm, peak_conc, peak_prom = _best_in_range(BPM_MIN, BPM_MAX, require_local_max=False)
    return (
        full_rms,
        cardiac_rms,
        chew_conc,
        chew_prom,
        chew_bpm,
        peak_bpm,
        peak_conc,
        peak_prom,
        pwr,
        denom_e,
        med_cardiac,
    )


def _local_alias_collision(
    pwr: Dict[int, float],
    total_e: float,
    med_cardiac: float,
    bpm_cand: int,
    conc_thr: float,
    prom_thr: float,
    tol_bpm: int = 9,
) -> Tuple[bool, int, float, float]:
    """Check if a kinematic PSD has a prominent peak colliding with bpm_cand, 0.5*bpm_cand, or 2*bpm_cand."""
    targets: List[int] = [bpm_cand]
    half_b = int(round(0.5 * bpm_cand))
    if BPM_MIN <= half_b <= BPM_MAX:
        targets.append(half_b)
    dbl_b = 2 * bpm_cand
    if BPM_MIN <= dbl_b <= BPM_MAX:
        targets.append(dbl_b)

    best_hit = (False, bpm_cand, 0.0, 0.0)
    for tgt in targets:
        lo = max(BPM_MIN, tgt - tol_bpm)
        hi = min(BPM_MAX, tgt + tol_bpm)
        # Find local maximum inside the ±9 BPM (±0.15 Hz) collision window
        b_loc = lo
        v_loc = -1.0
        for b in range(lo, hi + 1):
            if pwr[b] > v_loc:
                v_loc = pwr[b]
                b_loc = b
        lobe_e = sum(pwr[k] for k in range(max(KIN_BPM_LO, b_loc - 4), min(KIN_BPM_HI, b_loc + 4) + 1))
        conc = lobe_e / total_e
        peak_mean = sum(pwr[k] for k in range(max(BPM_MIN, b_loc - 2), min(BPM_MAX, b_loc + 2) + 1)) / 5.0
        prom = peak_mean / med_cardiac
        if conc >= conc_thr and prom >= prom_thr:
            if not best_hit[0] or conc > best_hit[2]:
                best_hit = (True, b_loc, conc, prom)
    return best_hit


def _summarize_roi_group(
    roi_rgbs: Sequence[Sequence[Tuple[float, float, float]]],
    roi_pos_traces: Sequence[List[float]],
    roi_dfts: Sequence[Tuple[Dict[int, complex], Dict[int, float]]],
    roi_halves: Sequence[Tuple[Dict[int, float], Dict[int, float]]],
) -> _ROISpectralSummary:
    """Compute MirrXor-aligned pooled POS, per-ROI phase coherence, split-half support, and peak margin."""
    pooled_rgb = _pool_rgb(roi_rgbs)
    pooled_smooth = _box_smooth_rgb_5(pooled_rgb)
    pooled_pos = _winsorize_mad(pos_trace(pooled_smooth))
    amp = _rms(pooled_pos)
    common = _common_mode_ratio(roi_rgbs)

    _, pool_pwr, _ = dft_1bpm_600(pooled_pos, BPM_SEARCH_LO, BPM_SEARCH_HI, detrend=False)
    pool_cardiac_sum = max(1e-15, sum(pool_pwr[b] for b in range(BPM_MIN, BPM_MAX + 1)))
    pool_norm = {b: pool_pwr[b] / pool_cardiac_sum for b in range(BPM_MIN, BPM_MAX + 1)}

    # Check outside-band dominance over 30..210 BPM
    all_sum = max(1e-15, sum(pool_pwr[b] for b in range(BPM_SEARCH_LO, BPM_SEARCH_HI + 1)))
    strongest_all = max(range(BPM_SEARCH_LO, BPM_SEARCH_HI + 1), key=lambda b: pool_pwr[b])
    outside_band = (strongest_all < BPM_MIN or strongest_all > BPM_MAX) and (
        pool_pwr[strongest_all] / all_sum >= 0.28
    )

    m = len(roi_dfts)
    inv_m = 1.0 / float(m)
    roi_norms = [_normalize_cardiac(p) for _, p in roi_dfts]

    phase: Dict[int, float] = {}
    support_bins: Dict[int, float] = {}
    score: Dict[int, float] = {}

    for b in range(BPM_MIN, BPM_MAX + 1):
        c_sum = 0j
        p_sum = 0.0
        norm_sum = 0.0
        sup_sum = 0.0
        for r_idx in range(m):
            c_val = roi_dfts[r_idx][0][b]
            c_sum += c_val
            p_sum += roi_dfts[r_idx][1][b]
            norm_sum += roi_norms[r_idx][b]
            h1, h2 = roi_halves[r_idx]
            sup_sum += h1[b] if h1[b] < h2[b] else h2[b]
        c_mean = c_sum * inv_m
        p_mean = p_sum * inv_m
        ph = (c_mean.real * c_mean.real + c_mean.imag * c_mean.imag) / max(1e-15, p_mean)
        phase[b] = ph
        support_bins[b] = sup_sum * inv_m
        mean_roi_spec = norm_sum * inv_m
        score[b] = 0.50 * pool_norm[b] + 0.50 * mean_roi_spec * (0.40 + 0.60 * ph)

    bpm_cand = max(range(BPM_MIN, BPM_MAX + 1), key=lambda b: score[b])
    peak_score = score[bpm_cand]

    competing = 0.0
    for b in range(BPM_MIN, BPM_MAX + 1):
        if abs(b - bpm_cand) >= 8 and score[b] > competing:
            competing = score[b]
    margin = peak_score - competing

    peak_phase = max(phase[b] for b in range(max(BPM_MIN, bpm_cand - 2), min(BPM_MAX, bpm_cand + 2) + 1))
    support = sum(support_bins[b] for b in range(max(BPM_MIN, bpm_cand - 2), min(BPM_MAX, bpm_cand + 2) + 1))
    mass = sum(pool_norm[b] for b in range(max(BPM_MIN, bpm_cand - 3), min(BPM_MAX, bpm_cand + 3) + 1))

    return _ROISpectralSummary(
        bpm_cand=bpm_cand,
        amp=amp,
        common=common,
        peak_phase=peak_phase,
        support=support,
        mass=mass,
        margin=margin,
        outside_band=outside_band,
        peak_score=peak_score,
    )


@dataclass
class PrecomputedWindow:
    """Shared per-trial extraction reused across all 5 policies for fast benchmarking."""

    valid: bool
    legacy_3roi: Optional[_ROISpectralSummary] = None
    full_4roi: Optional[_ROISpectralSummary] = None
    upper_2roi: Optional[_ROISpectralSummary] = None
    kin: Optional[_KinematicSummary] = None


def precompute_window(rois: ROIWindow, kin: KinematicsWindow) -> PrecomputedWindow:
    """Validate inputs and extract per-ROI POS spectra and visual kinematics once."""
    for name in ROI_NAMES:
        seq = rois.by_name(name)
        if len(seq) != WINDOW_FRAMES or not _all_finite_rgb(seq):
            return PrecomputedWindow(valid=False)
    for attr in (
        "d_jaw", "mar", "lip_strain", "brow_height",
        "yaw_deg", "pitch_deg", "forehead_skin_frac", "cheek_skin_frac",
    ):
        seq = getattr(kin, attr)
        if len(seq) != WINDOW_FRAMES or not _all_finite_1d(seq):
            return PrecomputedWindow(valid=False)

    raw_by_roi = {name: rois.by_name(name) for name in ROI_NAMES}
    pos_by_roi: Dict[str, List[float]] = {}
    dft_by_roi: Dict[str, Tuple[Dict[int, complex], Dict[int, float]]] = {}
    halves_by_roi: Dict[str, Tuple[Dict[int, float], Dict[int, float]]] = {}

    for name in ROI_NAMES:
        sm = _box_smooth_rgb_5(raw_by_roi[name])
        tr = _winsorize_mad(pos_trace(sm))
        pos_by_roi[name] = tr
        comp, pwr, _ = dft_1bpm_600(tr, BPM_MIN, BPM_MAX, detrend=False)
        dft_by_roi[name] = (comp, pwr)
        h1 = _normalize_cardiac(power_1bpm_300(tr[:HALF_FRAMES]))
        h2 = _normalize_cardiac(power_1bpm_300(tr[HALF_FRAMES:]))
        halves_by_roi[name] = (h1, h2)

    # Legacy 3-ROI combines forehead (glabella + medial_forehead averaged) with left & right malar
    fh_avg_rgb = _pool_rgb([raw_by_roi["glabella"], raw_by_roi["medial_forehead"]])
    fh_pos = _winsorize_mad(pos_trace(_box_smooth_rgb_5(fh_avg_rgb)))
    fh_comp, fh_pwr, _ = dft_1bpm_600(fh_pos, BPM_MIN, BPM_MAX, detrend=False)
    fh_halves = (
        _normalize_cardiac(power_1bpm_300(fh_pos[:HALF_FRAMES])),
        _normalize_cardiac(power_1bpm_300(fh_pos[HALF_FRAMES:])),
    )

    legacy_3roi = _summarize_roi_group(
        [fh_avg_rgb, raw_by_roi["left_malar"], raw_by_roi["right_malar"]],
        [fh_pos, pos_by_roi["left_malar"], pos_by_roi["right_malar"]],
        [(fh_comp, fh_pwr), dft_by_roi["left_malar"], dft_by_roi["right_malar"]],
        [fh_halves, halves_by_roi["left_malar"], halves_by_roi["right_malar"]],
    )

    full_4roi = _summarize_roi_group(
        [raw_by_roi[n] for n in ROI_NAMES],
        [pos_by_roi[n] for n in ROI_NAMES],
        [dft_by_roi[n] for n in ROI_NAMES],
        [halves_by_roi[n] for n in ROI_NAMES],
    )

    upper_2roi = _summarize_roi_group(
        [raw_by_roi[n] for n in UPPER_ROIS],
        [pos_by_roi[n] for n in UPPER_ROIS],
        [dft_by_roi[n] for n in UPPER_ROIS],
        [halves_by_roi[n] for n in UPPER_ROIS],
    )

    # Optical cheek-vs-forehead POS RMS divergence ratio
    cheek_rms = 0.5 * (_rms(pos_by_roi["left_malar"]) + _rms(pos_by_roi["right_malar"]))
    upper_rms = 0.5 * (_rms(pos_by_roi["glabella"]) + _rms(pos_by_roi["medial_forehead"]))
    cheek_vs_fh = cheek_rms / max(1e-6, upper_rms)

    # Microphone-free kinematics summary
    (
        jaw_rms, jaw_c_rms, jaw_chew_c, jaw_chew_p, jaw_chew_b,
        jaw_pk_b, jaw_pk_c, jaw_pk_p, jaw_pwr, jaw_e, jaw_med,
    ) = _analyze_kinematic_spectrum(kin.d_jaw)

    (
        mar_rms, mar_c_rms, mar_chew_c, mar_chew_p, mar_chew_b,
        mar_pk_b, mar_pk_c, mar_pk_p, mar_pwr, mar_e, mar_med,
    ) = _analyze_kinematic_spectrum(kin.mar)

    lip_det = _linear_detrend(kin.lip_strain)
    lip_rms = _rms(lip_det)
    lip_mean_abs = sum(abs(v) for v in kin.lip_strain) / WINDOW_FRAMES

    brow_rms, brow_c_rms, *_ = _analyze_kinematic_spectrum(kin.brow_height, fast_10hz=True)
    brow_med = statistics.median(kin.brow_height)
    brow_p95_dev = _percentile([abs(v - brow_med) for v in kin.brow_height], 95.0)

    (
        _, pitch_c_rms, _, _, _,
        pitch_pk_b, pitch_pk_c, pitch_pk_p, pitch_pwr, pitch_e, pitch_med,
    ) = _analyze_kinematic_spectrum(kin.pitch_deg, fast_10hz=True)
    (
        _, yaw_c_rms, _, _, _,
        yaw_pk_b, yaw_pk_c, yaw_pk_p, yaw_pwr, yaw_e, yaw_med,
    ) = _analyze_kinematic_spectrum(kin.yaw_deg, fast_10hz=True)

    yaw_p90_abs = _percentile([abs(v) for v in kin.yaw_deg], 90.0)
    pitch_p90_abs = _percentile([abs(v) for v in kin.pitch_deg], 90.0)

    # Smooth 5-frame pose before differentiating to suppress 30 fps landmark micro-jitter
    yaw_sm = _box_smooth_1d_5(kin.yaw_deg)
    pitch_sm = _box_smooth_1d_5(kin.pitch_deg)
    ang_speeds: List[float] = []
    for i in range(1, WINDOW_FRAMES - 1):
        dy = (yaw_sm[i + 1] - yaw_sm[i - 1]) * (0.5 * FPS)
        dp = (pitch_sm[i + 1] - pitch_sm[i - 1]) * (0.5 * FPS)
        ang_speeds.append(math.hypot(dy, dp))
    ang_vel_p90 = _percentile(ang_speeds, 90.0)

    if pitch_c_rms >= yaw_c_rms:
        pose_c_rms = pitch_c_rms
        pose_pk_b, pose_pk_c, pose_pk_p = pitch_pk_b, pitch_pk_c, pitch_pk_p
    else:
        pose_c_rms = yaw_c_rms
        pose_pk_b, pose_pk_c, pose_pk_p = yaw_pk_b, yaw_pk_c, yaw_pk_p

    fh_skin_p10 = _percentile(kin.forehead_skin_frac, 10.0)
    ch_skin_p10 = _percentile(kin.cheek_skin_frac, 10.0)

    kin_summary = _KinematicSummary(
        jaw_rms=jaw_rms,
        jaw_cardiac_rms=jaw_c_rms,
        jaw_chew_conc=jaw_chew_c,
        jaw_chew_prom=jaw_chew_p,
        jaw_chew_bpm=jaw_chew_b,
        jaw_peak_bpm=jaw_pk_b,
        jaw_peak_conc=jaw_pk_c,
        jaw_peak_prom=jaw_pk_p,
        jaw_pwr=jaw_pwr,
        jaw_total_e=jaw_e,
        jaw_med_cardiac=jaw_med,
        mar_rms=mar_rms,
        mar_cardiac_rms=mar_c_rms,
        mar_chew_conc=mar_chew_c,
        mar_chew_prom=mar_chew_p,
        mar_chew_bpm=mar_chew_b,
        mar_peak_bpm=mar_pk_b,
        mar_peak_conc=mar_pk_c,
        mar_peak_prom=mar_pk_p,
        mar_pwr=mar_pwr,
        mar_total_e=mar_e,
        mar_med_cardiac=mar_med,
        lip_strain_rms=lip_rms,
        lip_strain_mean_abs=lip_mean_abs,
        brow_rms=brow_rms,
        brow_cardiac_rms=brow_c_rms,
        brow_p95_dev=brow_p95_dev,
        yaw_p90_abs=yaw_p90_abs,
        pitch_p90_abs=pitch_p90_abs,
        ang_vel_p90=ang_vel_p90,
        pose_cardiac_rms=pose_c_rms,
        pose_peak_bpm=pose_pk_b,
        pose_peak_conc=pose_pk_c,
        pose_peak_prom=pose_pk_p,
        pitch_pwr=pitch_pwr,
        pitch_total_e=pitch_e,
        pitch_med_cardiac=pitch_med,
        yaw_pwr=yaw_pwr,
        yaw_total_e=yaw_e,
        yaw_med_cardiac=yaw_med,
        forehead_skin_p10=fh_skin_p10,
        cheek_skin_p10=ch_skin_p10,
        cheek_vs_forehead_ratio=cheek_vs_fh,
    )

    return PrecomputedWindow(
        valid=True,
        legacy_3roi=legacy_3roi,
        full_4roi=full_4roi,
        upper_2roi=upper_2roi,
        kin=kin_summary,
    )


# ---------------------------------------------------------------------------
# Quality gates, P0 spectral veto, P1 guarded upper-forehead fallback
# ---------------------------------------------------------------------------

def _check_rppg_quality(s: _ROISpectralSummary, strict_upper: bool = False) -> Optional[str]:
    """MirrXor-aligned spectral & cross-ROI quality gates."""
    if s.amp < 0.0001:
        return "flat"
    if s.outside_band:
        return "outside_band"
    if not (55 <= s.bpm_cand <= 165):
        return "edge"
    if not strict_upper:
        if s.common < 0.35 or s.common > 0.96:
            return "spatial_correlation"
        if s.peak_phase < 0.40 or s.support < 0.015:
            return "unstable"
        if s.mass < 0.14:
            return "weak_peak"
        if s.margin < 0.025:
            return "competing_peak"
    else:
        # Tightened 2-sub-patch upper-face gates per docs/talking-motion-artifact-rppg.md §8 P1
        if s.peak_phase < 0.45 or s.support < 0.018:
            return "unstable_upper"
        if s.mass < 0.15:
            return "weak_peak_upper"
        if s.margin < 0.030:
            return "competing_peak_upper"
    return None


def _check_p0_kinematic_veto(
    kin: _KinematicSummary,
    bpm_cand: Optional[int],
) -> List[str]:
    """P0 Microphone-free jaw-kinematics & head-pose spectral veto."""
    reasons: List[str] = []

    # P0a: Narrowband chewing periodicity inside 0.85-2.30 Hz (51-138 BPM)
    jaw_chewing = (
        kin.jaw_cardiac_rms >= 0.015
        and kin.jaw_chew_conc >= 0.25
        and kin.jaw_chew_prom >= 6.0
    )
    mar_chewing = (
        kin.mar_cardiac_rms >= 0.020
        and kin.mar_chew_conc >= 0.25
        and kin.mar_chew_prom >= 6.0
    )
    if jaw_chewing or mar_chewing:
        reasons.append("active_chewing")

    # P0c (global): Sustained narrowband in-band head-bobbing in 0.70-3.00 Hz
    if (
        kin.pose_cardiac_rms >= 1.0
        and kin.pose_peak_conc >= 0.28
        and kin.pose_peak_prom >= 6.0
    ):
        reasons.append("head_bob_aliasing")

    if bpm_cand is not None:
        # P0b: Candidate-peak collision (±9 BPM / ±0.15 Hz, fundamental, 0.5x, or 2x harmonic)
        jaw_hit = False
        if kin.jaw_cardiac_rms >= 0.014:
            hit, _, _, _ = _local_alias_collision(
                kin.jaw_pwr, kin.jaw_total_e, kin.jaw_med_cardiac,
                bpm_cand, conc_thr=0.16, prom_thr=6.0, tol_bpm=9,
            )
            jaw_hit = jaw_hit or hit
        if kin.mar_cardiac_rms >= 0.020:
            hit, _, _, _ = _local_alias_collision(
                kin.mar_pwr, kin.mar_total_e, kin.mar_med_cardiac,
                bpm_cand, conc_thr=0.16, prom_thr=6.0, tol_bpm=9,
            )
            jaw_hit = jaw_hit or hit
        if jaw_hit and "jaw_motion_aliasing" not in reasons:
            reasons.append("jaw_motion_aliasing")

        # P0c (peak collision): Pose oscillation colliding with candidate cardiac peak
        if kin.pose_cardiac_rms >= 0.85 and "head_bob_aliasing" not in reasons:
            p_hit, _, _, _ = _local_alias_collision(
                kin.pitch_pwr, kin.pitch_total_e, kin.pitch_med_cardiac,
                bpm_cand, conc_thr=0.18, prom_thr=6.0, tol_bpm=9,
            )
            y_hit, _, _, _ = _local_alias_collision(
                kin.yaw_pwr, kin.yaw_total_e, kin.yaw_med_cardiac,
                bpm_cand, conc_thr=0.18, prom_thr=6.0, tol_bpm=9,
            )
            if p_hit or y_hit:
                reasons.append("head_bob_aliasing")

    return reasons


def _lower_face_deformed(kin: _KinematicSummary) -> bool:
    """Microphone-free indicator that cheeks/jaw are deforming enough to drop cheeks."""
    return (
        kin.jaw_rms >= 0.018
        or kin.mar_rms >= 0.025
        or kin.lip_strain_rms >= 0.022
        or kin.lip_strain_mean_abs >= 0.045
        or kin.cheek_vs_forehead_ratio >= 2.3
        or kin.cheek_skin_p10 < 0.70
    )


def _diag_dict(s: _ROISpectralSummary, kin: _KinematicSummary) -> Dict[str, float]:
    return {
        "peak_phase": round(s.peak_phase, 4),
        "common": round(s.common, 4),
        "mass": round(s.mass, 4),
        "margin": round(s.margin, 4),
        "support": round(s.support, 4),
        "jaw_rms": round(kin.jaw_rms, 4),
        "jaw_cardiac_rms": round(kin.jaw_cardiac_rms, 4),
        "jaw_chew_conc": round(kin.jaw_chew_conc, 4),
        "pose_cardiac_rms": round(kin.pose_cardiac_rms, 4),
        "pose_peak_conc": round(kin.pose_peak_conc, 4),
        "brow_rms": round(kin.brow_rms, 4),
        "yaw_p90_abs": round(kin.yaw_p90_abs, 2),
        "forehead_skin_p10": round(kin.forehead_skin_p10, 3),
    }


def evaluate_precomputed(pre: PrecomputedWindow, policy: str) -> VetoResult:
    """Evaluate a precomputed window under one of the 5 benchmark policies."""
    if policy not in POLICIES:
        raise ValueError(f"Unknown policy: {policy!r}")
    if not pre.valid or pre.legacy_3roi is None or pre.full_4roi is None or pre.upper_2roi is None or pre.kin is None:
        return VetoResult(policy=policy, accepted=False, bpm=None, mode="vetoed", reasons=("invalid_input",))

    kin = pre.kin

    # 1. Legacy 3-ROI POS (MirrXor baseline: no jaw/pose veto, no forehead fallback)
    if policy == "legacy_3roi_pos":
        s = pre.legacy_3roi
        q_err = _check_rppg_quality(s, strict_upper=False)
        if q_err is not None:
            return VetoResult(policy=policy, accepted=False, bpm=None, mode="vetoed", reasons=(q_err,), diagnostics=_diag_dict(s, kin))
        return VetoResult(policy=policy, accepted=True, bpm=s.bpm_cand, mode="legacy_3roi", diagnostics=_diag_dict(s, kin))

    # 2. Always Forehead-Only (drops cheeks permanently; no P0 veto, no brow/pose guardrails)
    if policy == "always_forehead_only":
        s = pre.upper_2roi
        q_err = _check_rppg_quality(s, strict_upper=True)
        if q_err is not None:
            return VetoResult(policy=policy, accepted=False, bpm=None, mode="vetoed", reasons=(q_err,), diagnostics=_diag_dict(s, kin))
        return VetoResult(policy=policy, accepted=True, bpm=s.bpm_cand, mode="upper_forehead_fallback", diagnostics=_diag_dict(s, kin))

    # 3. Jaw Veto Only (P0 added to 4-ROI POS, NO P1 upper-forehead fallback)
    if policy == "jaw_veto_only":
        s = pre.full_4roi
        p0_reasons = _check_p0_kinematic_veto(kin, s.bpm_cand)
        if p0_reasons:
            return VetoResult(policy=policy, accepted=False, bpm=None, mode="vetoed", reasons=tuple(p0_reasons), diagnostics=_diag_dict(s, kin))
        q_err = _check_rppg_quality(s, strict_upper=False)
        if q_err is not None:
            return VetoResult(policy=policy, accepted=False, bpm=None, mode="vetoed", reasons=(q_err,), diagnostics=_diag_dict(s, kin))
        return VetoResult(policy=policy, accepted=True, bpm=s.bpm_cand, mode="full_4roi", diagnostics=_diag_dict(s, kin))

    # 4. Unguarded Forehead Fallback (P1 switching without P0 veto & without brow/pose/occlusion guardrails)
    if policy == "unguarded_forehead_fallback":
        if _lower_face_deformed(kin):
            s = pre.upper_2roi
            q_err = _check_rppg_quality(s, strict_upper=True)
            if q_err is not None:
                return VetoResult(policy=policy, accepted=False, bpm=None, mode="vetoed", reasons=(q_err,), diagnostics=_diag_dict(s, kin))
            return VetoResult(policy=policy, accepted=True, bpm=s.bpm_cand, mode="upper_forehead_fallback", diagnostics=_diag_dict(s, kin))
        s = pre.full_4roi
        q_err = _check_rppg_quality(s, strict_upper=False)
        if q_err is not None:
            return VetoResult(policy=policy, accepted=False, bpm=None, mode="vetoed", reasons=(q_err,), diagnostics=_diag_dict(s, kin))
        return VetoResult(policy=policy, accepted=True, bpm=s.bpm_cand, mode="full_4roi", diagnostics=_diag_dict(s, kin))

    # 5. Full Proposed P0 + P1 Guarded Policy (`p0_p1_guarded`)
    # Step A: Static extreme head-pose guardrail (fail closed on large multi-monitor yaw/pitch)
    if kin.yaw_p90_abs > 28.0 or kin.pitch_p90_abs > 25.0:
        return VetoResult(
            policy=policy, accepted=False, bpm=None, mode="vetoed",
            reasons=("head_turn",), diagnostics=_diag_dict(pre.full_4roi, kin),
        )

    # Step B: Global P0 rhythmic chewing / rhythmic head-bobbing veto (independent of mode)
    global_p0 = _check_p0_kinematic_veto(kin, bpm_cand=None)
    if global_p0:
        return VetoResult(
            policy=policy, accepted=False, bpm=None, mode="vetoed",
            reasons=tuple(global_p0), diagnostics=_diag_dict(pre.full_4roi, kin),
        )

    # Step C: Rapid non-periodic head-sweep guardrail
    if kin.ang_vel_p90 > 22.0:
        return VetoResult(
            policy=policy, accepted=False, bpm=None, mode="vetoed",
            reasons=("head_turn",), diagnostics=_diag_dict(pre.full_4roi, kin),
        )

    # Step C: Decide Full 4-ROI Fusion (quiet rest / calm pose) vs Conditional Upper-Forehead + Glabella Fallback
    if _lower_face_deformed(kin):
        s = pre.upper_2roi
        guard_reasons: List[str] = []
        if kin.forehead_skin_p10 < 0.80:
            guard_reasons.append("forehead_occluded")
        if kin.brow_rms > 0.015 or kin.brow_cardiac_rms > 0.010 or kin.brow_p95_dev > 0.040:
            guard_reasons.append("brow_furrow_motion")
        if kin.yaw_p90_abs > 25.0 or kin.pitch_p90_abs > 20.0 or kin.ang_vel_p90 > 18.0:
            guard_reasons.append("head_turn")
        if guard_reasons:
            return VetoResult(
                policy=policy, accepted=False, bpm=None, mode="vetoed",
                reasons=tuple(guard_reasons), diagnostics=_diag_dict(s, kin),
            )

        # Post-estimation P0 peak collision against upper-face candidate BPM
        peak_p0 = _check_p0_kinematic_veto(kin, bpm_cand=s.bpm_cand)
        if peak_p0:
            return VetoResult(
                policy=policy, accepted=False, bpm=None, mode="vetoed",
                reasons=tuple(peak_p0), diagnostics=_diag_dict(s, kin),
            )

        q_err = _check_rppg_quality(s, strict_upper=True)
        if q_err is not None:
            return VetoResult(
                policy=policy, accepted=False, bpm=None, mode="vetoed",
                reasons=(q_err,), diagnostics=_diag_dict(s, kin),
            )
        return VetoResult(
            policy=policy, accepted=True, bpm=s.bpm_cand,
            mode="upper_forehead_fallback", diagnostics=_diag_dict(s, kin),
        )

    # Calm lower-face path: retain full 4-ROI fusion for maximum resting SNR (H2c)
    s = pre.full_4roi
    # Still guard against severe brow wrinkling or forehead occlusion during calm-cheek periods
    if kin.forehead_skin_p10 < 0.70:
        return VetoResult(
            policy=policy, accepted=False, bpm=None, mode="vetoed",
            reasons=("forehead_occluded",), diagnostics=_diag_dict(s, kin),
        )
    if kin.brow_rms > 0.020 or kin.brow_cardiac_rms > 0.014:
        return VetoResult(
            policy=policy, accepted=False, bpm=None, mode="vetoed",
            reasons=("brow_furrow_motion",), diagnostics=_diag_dict(s, kin),
        )

    peak_p0 = _check_p0_kinematic_veto(kin, bpm_cand=s.bpm_cand)
    if peak_p0:
        return VetoResult(
            policy=policy, accepted=False, bpm=None, mode="vetoed",
            reasons=tuple(peak_p0), diagnostics=_diag_dict(s, kin),
        )

    q_err = _check_rppg_quality(s, strict_upper=False)
    if q_err is not None:
        return VetoResult(
            policy=policy, accepted=False, bpm=None, mode="vetoed",
            reasons=(q_err,), diagnostics=_diag_dict(s, kin),
        )
    return VetoResult(
        policy=policy, accepted=True, bpm=s.bpm_cand,
        mode="full_4roi", diagnostics=_diag_dict(s, kin),
    )


def evaluate_policy(rois: ROIWindow, kin: KinematicsWindow, policy: str = "p0_p1_guarded") -> VetoResult:
    """Convenience single-window entry point for a given policy."""
    pre = precompute_window(rois, kin)
    return evaluate_precomputed(pre, policy)
