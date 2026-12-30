"""Deterministic synthetic physiological HR, PTT, camera rPPG & Watch lag simulator."""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from typing import Callable, List, Sequence, Tuple

from .spectral import FS_HZ

REF_SIM_HZ = 10.0
PREWARM_S = 40.0
STRATIFIED_LAGS_S: Tuple[float, ...] = (4.0, 5.5, 7.0, 8.5, 10.0)


@dataclass(frozen=True)
class RefSample:
    time_s: float
    bpm: float
    ramp_sign: float  # +1, -1, or 0 for non-directional scenarios


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    group: str
    description: str
    duration_s: float
    scoring_zones: Tuple[Tuple[float, float], ...]
    is_ecg: bool = False
    has_directional_ramp: bool = False
    is_negative_control: bool = False


CORE_SCENARIO_SPECS: Tuple[ScenarioSpec, ...] = (
    ScenarioSpec(
        scenario_id="steady_calm",
        group="steady",
        description="Seated resting steady HR with mild RSA and slow drift",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
    ),
    ScenarioSpec(
        scenario_id="steady_hrv_noisy",
        group="steady",
        description="Seated steady HR with pronounced RSA+LF HRV and elevated optical/Watch noise",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
    ),
    ScenarioSpec(
        scenario_id="ramp_0p25",
        group="ramp",
        description="Boundary linear ramp |r| = 0.25 BPM/s across unknown 4-10 s Watch lag",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
        has_directional_ramp=True,
    ),
    ScenarioSpec(
        scenario_id="ramp_0p50",
        group="ramp",
        description="Moderate linear ramp |r| = 0.50 BPM/s across unknown 4-10 s Watch lag",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
        has_directional_ramp=True,
    ),
    ScenarioSpec(
        scenario_id="ramp_1p00",
        group="ramp",
        description="Steep linear ramp |r| = 1.00 BPM/s (legacy +-5 BPM gate leak boundary)",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
        has_directional_ramp=True,
    ),
    ScenarioSpec(
        scenario_id="ramp_2p00",
        group="ramp",
        description="Fast exertion-recovery linear ramp |r| = 2.00 BPM/s",
        duration_s=140.0,
        scoring_zones=((30.0, 50.0), (95.0, 115.0)),
        has_directional_ramp=True,
    ),
    ScenarioSpec(
        scenario_id="ramp_3p00",
        group="ramp",
        description="Extreme sprint/recovery linear ramp |r| = 3.00 BPM/s",
        duration_s=110.0,
        scoring_zones=((28.0, 38.0), (78.0, 88.0)),
        has_directional_ramp=True,
    ),
    ScenarioSpec(
        scenario_id="post_exertion_recovery",
        group="ramp",
        description="Exponential post-exertion HRR curve decaying from -2 BPM/s into steady tail",
        duration_s=120.0,
        scoring_zones=((25.0, 95.0),),
    ),
    ScenarioSpec(
        scenario_id="orthostatic_stand",
        group="transient",
        description="Seated-to-standing orthostatic surge + baroreflex rebound + standing plateau",
        duration_s=110.0,
        scoring_zones=((25.0, 85.0),),
    ),
    ScenarioSpec(
        scenario_id="short_burst_transient",
        group="transient",
        description="Calm session with two 6-10 s raised-cosine HR bursts (+14..22 BPM)",
        duration_s=100.0,
        scoring_zones=((25.0, 80.0),),
    ),
    ScenarioSpec(
        scenario_id="watch_lag_grid_0p75",
        group="lag_grid",
        description="Stratified Watch lag grid {4.0, 5.5, 7.0, 8.5, 10.0} s on |r| = 0.75 BPM/s ramp",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
        has_directional_ramp=True,
    ),
    ScenarioSpec(
        scenario_id="watch_workout_gaps",
        group="gaps",
        description="Mixed calm + 0.40 BPM/s shift with irregular 3.5-7 s cadence and 7-12 s dropout gaps",
        duration_s=110.0,
        scoring_zones=((25.0, 85.0),),
    ),
    ScenarioSpec(
        scenario_id="ecg_zero_lag_control",
        group="control",
        description="Polar H10 1 Hz chest ECG control (tau_ref = 0.0 s) on |r| = 0.75 BPM/s ramp",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
        is_ecg=True,
        has_directional_ramp=True,
    ),
)

ADVERSARIAL_SCENARIO_SPECS: Tuple[ScenarioSpec, ...] = (
    ScenarioSpec(
        scenario_id="neg_white_noise",
        group="negative_control",
        description="Zero-pulse pure Gaussian white camera noise paired with calm Watch HR",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
        is_negative_control=True,
    ),
    ScenarioSpec(
        scenario_id="neg_colored_motion_noise",
        group="negative_control",
        description="Zero-pulse in-band 2-pole colored motion noise (45.8 BPM BW) paired with calm Watch HR",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
        is_negative_control=True,
    ),
    ScenarioSpec(
        scenario_id="stress_low_snr_cardiac",
        group="adversarial_stress",
        description="Borderline low-SNR steady cardiac pulse (sigma_c = 1.50) at 0.045 vs 0.09 cliff",
        duration_s=100.0,
        scoring_zones=((25.0, 75.0),),
    ),
    ScenarioSpec(
        scenario_id="stress_adversarial_bursts",
        group="adversarial_stress",
        description="Sharp 5-8 s burst + 3 s step jump at extreme Watch lags {4.0, 10.0} s",
        duration_s=110.0,
        scoring_zones=((25.0, 85.0),),
    ),
)

SCENARIO_SPECS: Tuple[ScenarioSpec, ...] = CORE_SCENARIO_SPECS + ADVERSARIAL_SCENARIO_SPECS

SCENARIO_BY_ID = {spec.scenario_id: spec for spec in SCENARIO_SPECS}


@dataclass
class TrialData:
    scenario_id: str
    seed: int
    duration_s: float
    is_ecg: bool
    tau_watch_true: float
    tau_bench_cal: float
    watch_kernel: str
    ptt_base_s: float
    cam_signal: List[float]
    ref_times: List[float]
    ref_bpms: List[float]
    anchors: List[RefSample]
    anchor_oracle_steady: Optional[List[bool]] = None


def _make_rng(scenario_id: str, seed: int) -> random.Random:
    digest = hashlib.sha256(f"{scenario_id}:{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _causal_gamma2_filter(xs: Sequence[float], tau_s: float, dt: float) -> List[float]:
    """2-pole causal IIR filter with exact discrete linear-ramp lag = tau_s.

    Each stage y[n] = alpha * y[n-1] + (1 - alpha) * x[n] with alpha = theta / (theta + dt)
    has exact steady-state ramp lag theta = tau_s / 2, so 2 stages yield lag = tau_s.
    """
    if tau_s <= 0.0:
        return list(xs)
    theta = 0.5 * tau_s
    alpha = theta / (theta + dt)
    one_m = 1.0 - alpha
    y1 = xs[0]
    y2 = xs[0]
    out = [0.0] * len(xs)
    for i, x in enumerate(xs):
        y1 = alpha * y1 + one_m * x
        y2 = alpha * y2 + one_m * y1
        out[i] = y2
    return out


def _causal_boxcar_filter(xs: Sequence[float], tau_s: float, dt: float) -> List[float]:
    """Causal moving-average filter with exact discrete linear-ramp lag = tau_s."""
    if tau_s <= 0.0:
        return list(xs)
    m = max(1, int(round(2.0 * tau_s / dt)) + 1)
    out = [0.0] * len(xs)
    running = 0.0
    for i, x in enumerate(xs):
        running += x
        if i >= m:
            running -= xs[i - m]
            out[i] = running / float(m)
        else:
            out[i] = running / float(i + 1)
    return out


def _in_zones(t: float, zones: Sequence[Tuple[float, float]]) -> bool:
    for lo, hi in zones:
        if lo <= t <= hi:
            return True
    return False


def _build_trajectory(
    spec: ScenarioSpec,
    rng: random.Random,
    trial_index: int,
    *,
    balanced_lag_kernels: bool = False,
) -> Tuple[
    Callable[[float], float],  # hr_true(t)
    Callable[[float], float],  # ptt_delta_bp(t)
    Callable[[float], float],  # ramp_sign(t)
    float,                     # sigma_cam
    float,                     # sigma_ref
    Tuple[float, float],       # cadence_range_s
    List[Tuple[float, float]], # dropout_gaps
    float,                     # tau_watch
    str,                       # watch_kernel
    str,                       # cam_mode: "cardiac", "white_noise", "colored_motion"
]:
    sid = spec.scenario_id
    sigma_cam = 0.35
    sigma_ref = 0.45
    cadence_range = (3.8, 6.2)
    dropout_gaps: List[Tuple[float, float]] = []
    watch_kernel = "gamma2"
    cam_mode = "cardiac"

    if spec.is_ecg:
        tau_watch = 0.0
        watch_kernel = "none"
        sigma_ref = 0.15
        cadence_range = (1.0, 1.0)
    elif sid == "watch_lag_grid_0p75":
        lag_idx = trial_index % len(STRATIFIED_LAGS_S)
        rep_idx = trial_index // len(STRATIFIED_LAGS_S)
        tau_watch = STRATIFIED_LAGS_S[lag_idx]
        if balanced_lag_kernels:
            watch_kernel = "boxcar" if (rep_idx % 2 == 1) else "gamma2"
        else:
            watch_kernel = "boxcar" if (rep_idx % 3 == 2) else "gamma2"
    elif sid == "stress_adversarial_bursts":
        tau_watch = 4.0 if (trial_index % 2 == 0) else 10.0
        watch_kernel = "boxcar" if ((trial_index // 2) % 2 == 1) else "gamma2"
    else:
        tau_watch = rng.uniform(4.0, 10.0)

    sign_alt = 1.0 if (trial_index % 2 == 0) else -1.0
    rsa_phase = rng.uniform(0.0, 2.0 * math.pi)
    lf_phase = rng.uniform(0.0, 2.0 * math.pi)

    def zero_fn(_t: float) -> float:
        return 0.0

    ptt_bp_fn: Callable[[float], float] = zero_fn
    ramp_sign_fn: Callable[[float], float] = zero_fn

    if sid == "steady_calm":
        hr0 = rng.uniform(62.0, 84.0)
        a_rsa = rng.uniform(0.8, 1.8)
        f_rsa = rng.uniform(0.20, 0.30)
        drift = rng.uniform(-0.03, 0.03)

        def hr_fn(t: float) -> float:
            t_c = max(0.0, t)
            return hr0 + drift * (t_c - 50.0) + a_rsa * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

    elif sid == "steady_hrv_noisy":
        sigma_cam = 0.65
        sigma_ref = 0.70
        cadence_range = (3.5, 6.5)
        hr0 = rng.uniform(58.0, 90.0)
        a_rsa = rng.uniform(2.0, 3.5)
        f_rsa = rng.uniform(0.16, 0.28)
        a_lf = rng.uniform(0.8, 1.5)
        f_lf = rng.uniform(0.08, 0.12)
        drift = rng.uniform(-0.06, 0.06)

        def hr_fn(t: float) -> float:
            t_c = max(0.0, t)
            return (
                hr0
                + drift * (t_c - 50.0)
                + a_rsa * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)
                + a_lf * math.sin(2.0 * math.pi * f_lf * t + lf_phase)
            )

    elif sid in ("ramp_0p25", "ramp_0p50", "ramp_1p00", "watch_lag_grid_0p75", "ecg_zero_lag_control"):
        rate_map = {
            "ramp_0p25": 0.25,
            "ramp_0p50": 0.50,
            "ramp_1p00": 1.00,
            "watch_lag_grid_0p75": 0.75,
            "ecg_zero_lag_control": 0.75,
        }
        r_abs = rate_map[sid]
        slope = sign_alt * r_abs
        if sid == "ramp_0p25":
            hr_start = rng.uniform(72.0, 82.0) if slope > 0 else rng.uniform(102.0, 112.0)
        elif sid == "ramp_0p50":
            hr_start = rng.uniform(64.0, 74.0) if slope > 0 else rng.uniform(120.0, 130.0)
        elif sid == "ramp_1p00":
            hr_start = 60.0 if slope > 0 else 160.0
        else:
            hr_start = 64.0 if slope > 0 else 144.0
        f_rsa = rng.uniform(0.22, 0.28)

        def hr_fn(t: float) -> float:
            return hr_start + slope * t + 0.8 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

        def ramp_sign_fn(_t: float) -> float:
            return sign_alt

    elif sid == "ramp_2p00":
        f_rsa = rng.uniform(0.22, 0.28)

        def hr_fn(t: float) -> float:
            if t <= 10.0:
                base = 60.0
            elif t <= 60.0:
                base = 60.0 + 2.0 * (t - 10.0)
            elif t <= 75.0:
                base = 160.0
            elif t <= 125.0:
                base = 160.0 - 2.0 * (t - 75.0)
            else:
                base = 60.0
            return base + 0.6 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

        def ramp_sign_fn(t: float) -> float:
            return 1.0 if t < 67.5 else -1.0

    elif sid == "ramp_3p00":
        f_rsa = rng.uniform(0.22, 0.28)

        def hr_fn(t: float) -> float:
            if t <= 10.0:
                base = 60.0
            elif t <= 44.0:
                base = 60.0 + 3.0 * (t - 10.0)
            elif t <= 60.0:
                base = 162.0
            elif t <= 94.0:
                base = 162.0 - 3.0 * (t - 60.0)
            else:
                base = 60.0
            return base + 0.6 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

        def ramp_sign_fn(t: float) -> float:
            return 1.0 if t < 52.0 else -1.0

    elif sid == "post_exertion_recovery":
        hr_peak = rng.uniform(135.0, 155.0)
        hr_rest = rng.uniform(68.0, 82.0)
        tau_rec = rng.uniform(28.0, 42.0)
        f_rsa = rng.uniform(0.22, 0.28)

        def hr_fn(t: float) -> float:
            if t <= 20.0:
                base = hr_peak
            else:
                base = hr_rest + (hr_peak - hr_rest) * math.exp(-(t - 20.0) / tau_rec)
            return base + 0.9 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

        def ptt_bp_fn(t: float) -> float:
            if t <= 20.0:
                return -0.025
            return -0.025 * math.exp(-(t - 20.0) / tau_rec)

    elif sid == "orthostatic_stand":
        hr0 = rng.uniform(64.0, 76.0)
        surge_amp = rng.uniform(22.0, 32.0)
        plateau_add = rng.uniform(10.0, 15.0)
        rebound_dip = rng.uniform(5.0, 9.0)
        f_rsa = rng.uniform(0.20, 0.28)

        def hr_fn(t: float) -> float:
            if t <= 25.0:
                base = hr0
            else:
                # Smooth logistic rise to standing plateau + transient peak at ~39 s + baroreflex dip at ~56 s.
                step = plateau_add / (1.0 + math.exp(-(t - 30.0) / 2.2))
                peak = (surge_amp - plateau_add) * math.exp(-0.5 * ((t - 39.0) / 4.8) ** 2)
                dip = -rebound_dip * math.exp(-0.5 * ((t - 56.0) / 4.5) ** 2)
                base = hr0 + step + peak + dip
            return base + 1.0 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

        def ptt_bp_fn(t: float) -> float:
            return -0.025 * math.exp(-0.5 * ((t - 39.0) / 5.0) ** 2)

    elif sid == "short_burst_transient":
        hr0 = rng.uniform(66.0, 82.0)
        amp1 = rng.uniform(14.0, 22.0)
        amp2 = rng.uniform(14.0, 22.0)
        dur1 = rng.uniform(6.0, 10.0)
        dur2 = rng.uniform(6.0, 10.0)
        f_rsa = rng.uniform(0.22, 0.28)

        def _raised_cos(t: float, center: float, width: float, amp: float) -> float:
            u = (t - center) / (0.5 * width)
            if abs(u) >= 1.0:
                return 0.0
            return 0.5 * amp * (1.0 + math.cos(math.pi * u))

        def hr_fn(t: float) -> float:
            b1 = _raised_cos(t, 38.0, dur1, amp1)
            b2 = _raised_cos(t, 68.0, dur2, amp2)
            return hr0 + b1 + b2 + 0.9 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

    elif sid == "watch_workout_gaps":
        cadence_range = (3.5, 7.0)
        hr0 = rng.uniform(68.0, 82.0)
        f_rsa = rng.uniform(0.22, 0.28)
        g1_start = rng.uniform(32.0, 42.0)
        g1_dur = rng.uniform(7.0, 12.0)
        g2_start = rng.uniform(62.0, 72.0)
        g2_dur = rng.uniform(7.0, 12.0)
        dropout_gaps = [(g1_start, g1_start + g1_dur), (g2_start, g2_start + g2_dur)]

        def hr_fn(t: float) -> float:
            if t <= 45.0:
                base = hr0
            elif t <= 75.0:
                base = hr0 + 0.40 * (t - 45.0)
            else:
                base = hr0 + 12.0
            return base + 0.9 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

    elif sid in ("neg_white_noise", "neg_colored_motion_noise"):
        cam_mode = "white_noise" if sid == "neg_white_noise" else "colored_motion"
        hr0 = rng.uniform(64.0, 84.0)
        a_rsa = rng.uniform(0.8, 1.5)
        f_rsa = rng.uniform(0.20, 0.30)
        drift = rng.uniform(-0.02, 0.02)

        def hr_fn(t: float) -> float:
            t_c = max(0.0, t)
            return hr0 + drift * (t_c - 50.0) + a_rsa * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

    elif sid == "stress_low_snr_cardiac":
        sigma_cam = 1.50
        sigma_ref = 0.70
        cadence_range = (3.5, 6.5)
        hr0 = rng.uniform(60.0, 88.0)
        a_rsa = rng.uniform(1.5, 2.5)
        f_rsa = rng.uniform(0.18, 0.28)
        drift = rng.uniform(-0.04, 0.04)

        def hr_fn(t: float) -> float:
            t_c = max(0.0, t)
            return hr0 + drift * (t_c - 50.0) + a_rsa * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

    elif sid == "stress_adversarial_bursts":
        hr0 = rng.uniform(66.0, 80.0)
        burst_amp = rng.uniform(18.0, 26.0)
        burst_dur = rng.uniform(5.0, 8.0)
        step_amp = rng.uniform(16.0, 22.0)
        f_rsa = rng.uniform(0.22, 0.28)

        def _raised_cos_adv(t: float, center: float, width: float, amp: float) -> float:
            u = (t - center) / (0.5 * width)
            if abs(u) >= 1.0:
                return 0.0
            return 0.5 * amp * (1.0 + math.cos(math.pi * u))

        def hr_fn(t: float) -> float:
            burst = _raised_cos_adv(t, 40.0, burst_dur, burst_amp)
            if t <= 66.5:
                step = 0.0
            elif t >= 69.5:
                step = step_amp
            else:
                step = 0.5 * step_amp * (1.0 - math.cos(math.pi * (t - 66.5) / 3.0))
            return hr0 + burst + step + 0.9 * math.sin(2.0 * math.pi * f_rsa * t + rsa_phase)

    else:
        raise ValueError(f"Unknown scenario_id: {sid}")

    return (
        hr_fn,
        ptt_bp_fn,
        ramp_sign_fn,
        sigma_cam,
        sigma_ref,
        cadence_range,
        dropout_gaps,
        tau_watch,
        watch_kernel,
        cam_mode,
    )


def _synthesize_colored_motion_noise(n_cam: int, rng: random.Random) -> List[float]:
    """Stationary 2-pole in-band colored motion noise (BW ~ 45.8 BPM) + 0.30 white noise."""
    f0_bpm = rng.uniform(65.0, 140.0)
    w0 = 2.0 * math.pi * (f0_bpm / 60.0) / FS_HZ
    r = 0.92
    c1 = 2.0 * r * math.cos(w0)
    c2 = r * r
    y1 = 0.0
    y2 = 0.0
    for _ in range(300):  # 10 s prewarm
        y0 = c1 * y1 - c2 * y2 + rng.gauss(0.0, 1.0)
        y2 = y1
        y1 = y0

    raw = [0.0] * n_cam
    sum_y = 0.0
    for i in range(n_cam):
        y0 = c1 * y1 - c2 * y2 + rng.gauss(0.0, 1.0)
        y2 = y1
        y1 = y0
        raw[i] = y0
        sum_y += y0

    mean_y = sum_y / float(n_cam)
    var_y = sum((v - mean_y) ** 2 for v in raw) / float(n_cam)
    inv_std = 1.0 / math.sqrt(var_y) if var_y > 1e-12 else 1.0
    return [(v - mean_y) * inv_std + 0.30 * rng.gauss(0.0, 1.0) for v in raw]


def _is_oracle_steady_window(hr_fn: Callable[[float], float], t_mid: float) -> bool:
    """True noiseless oracle check: |h2-h1| <= 2.5 BPM AND 20 s range <= 6.0 BPM."""
    t_lo = t_mid - 10.0
    vals = [hr_fn(t_lo + 0.5 * k) for k in range(41)]
    h1_mean = sum(vals[:20]) / 20.0
    h2_mean = sum(vals[21:]) / 20.0
    if abs(h2_mean - h1_mean) > 2.5:
        return False
    return (max(vals) - min(vals)) <= 6.0


def generate_trial(
    scenario_id: str,
    seed: int,
    trial_index: int = 0,
    *,
    balanced_lag_kernels: bool = False,
) -> TrialData:
    """Deterministically generate one complete synthetic camera + Watch/ECG trial."""
    spec = SCENARIO_BY_ID[scenario_id]
    rng = _make_rng(scenario_id, seed)

    (
        hr_fn,
        ptt_bp_fn,
        ramp_sign_fn,
        sigma_cam,
        sigma_ref,
        cadence_range,
        dropout_gaps,
        tau_watch,
        watch_kernel,
        cam_mode,
    ) = _build_trajectory(spec, rng, trial_index, balanced_lag_kernels=balanced_lag_kernels)

    duration_s = spec.duration_s
    ptt_base_s = 0.0 if spec.is_ecg else rng.uniform(0.05, 0.15)
    tau_bench_cal = 0.0 if spec.is_ecg else max(0.0, tau_watch + rng.uniform(-0.75, 0.75))

    # 1. Synthesize 30 Hz facial rPPG (or non-cardiac negative-control) waveform over [0, duration_s].
    n_cam = int(round(duration_s * FS_HZ)) + 1
    dt_cam = 1.0 / FS_HZ
    if cam_mode == "white_noise":
        cam_signal = [rng.gauss(0.0, 1.0) for _ in range(n_cam)]
    elif cam_mode == "colored_motion":
        cam_signal = _synthesize_colored_motion_noise(n_cam, rng)
    else:
        a2 = rng.uniform(0.15, 0.28)
        psi2 = rng.uniform(0.0, 2.0 * math.pi)
        phi = rng.uniform(0.0, 2.0 * math.pi)

        cam_signal = [0.0] * n_cam
        prev_hr = hr_fn(0.0)
        two_pi_over_60 = (2.0 * math.pi) / 60.0
        for i in range(n_cam):
            t = i * dt_cam
            hr_now = hr_fn(t)
            if i > 0:
                phi += two_pi_over_60 * 0.5 * (prev_hr + hr_now) * dt_cam
            prev_hr = hr_now
            cam_signal[i] = (
                math.sin(phi)
                + a2 * math.sin(2.0 * phi + psi2)
                + rng.gauss(0.0, sigma_cam)
            )

    # 2. Synthesize 10 Hz causally smoothed Watch (or unsmoothed ECG) reference trajectory.
    dt_ref = 1.0 / REF_SIM_HZ
    n_pre = int(round(PREWARM_S * REF_SIM_HZ))
    n_main = int(round(duration_s * REF_SIM_HZ)) + 1
    n_total = n_pre + n_main

    raw_ref = [0.0] * n_total
    for k in range(n_total):
        t = (k - n_pre) * dt_ref
        ptt_now = max(0.0, ptt_base_s + ptt_bp_fn(t))
        raw_ref[k] = hr_fn(t - ptt_now)

    if watch_kernel == "gamma2":
        smoothed_ref = _causal_gamma2_filter(raw_ref, tau_watch, dt_ref)
    elif watch_kernel == "boxcar":
        smoothed_ref = _causal_boxcar_filter(raw_ref, tau_watch, dt_ref)
    else:
        smoothed_ref = raw_ref

    def _interp_ref(t_query: float) -> float:
        pos = (t_query + PREWARM_S) * REF_SIM_HZ
        idx = int(math.floor(pos))
        if idx <= 0:
            return smoothed_ref[0]
        if idx >= n_total - 1:
            return smoothed_ref[-1]
        frac = pos - idx
        return smoothed_ref[idx] + frac * (smoothed_ref[idx + 1] - smoothed_ref[idx])

    # 3. Emit discrete Watch/ECG timestamps and samples.
    ref_times: List[float] = []
    ref_bpms: List[float] = []
    anchors: List[RefSample] = []

    if spec.is_ecg:
        t_cur = 0.0
        while t_cur <= duration_s + 1e-9:
            bpm_val = _interp_ref(t_cur) + rng.gauss(0.0, sigma_ref)
            ref_times.append(t_cur)
            ref_bpms.append(bpm_val)
            # Evaluate every 5 s in the scoring zone so anchor density matches Watch workout.
            if int(round(t_cur)) % 5 == 0 and _in_zones(t_cur, spec.scoring_zones):
                anchors.append(RefSample(time_s=t_cur, bpm=bpm_val, ramp_sign=ramp_sign_fn(t_cur)))
            t_cur = round(t_cur + 1.0, 6)
    else:
        t_cur = rng.uniform(0.5, 4.5)
        lo_dt, hi_dt = cadence_range
        while t_cur <= duration_s:
            in_gap = any(g0 <= t_cur <= g1 for g0, g1 in dropout_gaps)
            if not in_gap:
                bpm_val = _interp_ref(t_cur) + rng.gauss(0.0, sigma_ref)
                ref_times.append(t_cur)
                ref_bpms.append(bpm_val)
                if _in_zones(t_cur, spec.scoring_zones):
                    anchors.append(RefSample(time_s=t_cur, bpm=bpm_val, ramp_sign=ramp_sign_fn(t_cur)))
            t_cur += rng.uniform(lo_dt, hi_dt)

    anchor_oracle_steady = [
        False if spec.is_negative_control else _is_oracle_steady_window(hr_fn, a.time_s)
        for a in anchors
    ]

    return TrialData(
        scenario_id=scenario_id,
        seed=seed,
        duration_s=duration_s,
        is_ecg=spec.is_ecg,
        tau_watch_true=tau_watch,
        tau_bench_cal=tau_bench_cal,
        watch_kernel=watch_kernel,
        ptt_base_s=ptt_base_s,
        cam_signal=cam_signal,
        ref_times=ref_times,
        ref_bpms=ref_bpms,
        anchors=anchors,
        anchor_oracle_steady=anchor_oracle_steady,
    )
