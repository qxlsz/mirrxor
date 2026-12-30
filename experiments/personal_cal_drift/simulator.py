"""7-day 30-subject 3-ROI longitudinal rPPG & Watch cohort simulator.

Generates synthetic calibration (Days 1-2) and unseen future test (Days 3-7)
sessions across Fitzpatrick strata (I-II, III-IV, V-VI) under 9 locked stress
regimes. Pure Python stdlib only; no participant data or network I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Dict, List, Optional, Tuple

FITZPATRICK_STRATA: Tuple[str, str, str] = ("I-II", "III-IV", "V-VI")
ROI_NAMES: Tuple[str, str, str] = ("forehead", "malar_left", "malar_right")

REGIME_ORDER: Tuple[str, ...] = (
    "clean_steady_watch",
    "biased_watch_dark_skin",
    "unaligned_watch_lag",
    "watch_spike_corruption",
    "day4_lighting_seat_shift",
    "day5_person_swap",
    "insufficient_1day_cal",
    "null_no_benefit",
    "uniform_unidentifiable_offset",
)

CALIBRATION_DAYS: Tuple[int, int] = (1, 2)
TEST_DAYS: Tuple[int, ...] = (3, 4, 5, 6, 7)
WINDOWS_PER_DAY: int = 6
WINDOW_DURATION_S: float = 20.0

# Per-stratum baseline ROI measurement noise SD (BPM)
_BASE_NOISE_SD: Dict[str, float] = {
    "I-II": 1.15,
    "III-IV": 1.30,
    "V-VI": 1.45,
}

# Per-stratum systematic ROI optical bias ranges (primary_bad, secondary_bad) in BPM
_ROI_BIAS_RANGE: Dict[str, Tuple[Tuple[float, float], Tuple[float, float]]] = {
    "I-II": ((4.0, 5.6), (2.6, 4.0)),
    "III-IV": ((4.4, 6.0), (3.0, 4.4)),
    "V-VI": ((5.0, 6.8), (3.6, 5.0)),
}


@dataclass(frozen=True)
class SubjectProfile:
    """Synthetic participant physiology and facial-ROI optical parameters."""

    person_id: str
    tone: str
    rest_hr: float
    activity_shift: float
    recovery_shift: float
    roi_biases: Tuple[float, float, float]
    clean_roi_idx: int
    base_noise_sd: float
    swap_partner_rest_hr: float
    swap_partner_roi_biases: Tuple[float, float, float]
    swap_partner_clean_roi_idx: int


@dataclass(frozen=True)
class WindowSample:
    """Single 20 s physical window for one person on one calendar day."""

    person_id: str
    tone: str
    day: int
    slot: int
    start_s: float
    duration_s: float
    role: str
    state: str
    roi_bpms: Tuple[float, float, float]
    roi_qualities: Tuple[float, float, float]
    pop_bpm: float
    quality: float
    watch_bpm: Optional[float]
    reference_bpm: float
    true_bpm: float
    lighting_index: float
    seat_distance_index: float
    background_index: float

    @property
    def window_id(self) -> str:
        return f"{self.person_id}-d{self.day}-w{self.slot:02d}"


@dataclass(frozen=True)
class CohortData:
    """Complete 7-day longitudinal cohort for one seed and stress regime."""

    seed: int
    regime: str
    subjects: Tuple[SubjectProfile, ...]
    calibration_windows: Tuple[WindowSample, ...]
    test_windows: Tuple[WindowSample, ...]


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _make_roi_biases(
    rng: random.Random,
    tone: str,
    *,
    has_roi_shift: bool,
    uniform_offset: float = 0.0,
    forced_clean_idx: Optional[int] = None,
) -> Tuple[Tuple[float, float, float], int]:
    """Generate persistent per-ROI optical biases for one participant."""
    if not has_roi_shift:
        if uniform_offset != 0.0:
            return (uniform_offset, uniform_offset, uniform_offset), 0
        # Nearly unbiased camera across all 3 ROIs (small harmless +/-0.25 BPM variance)
        biases = tuple(rng.uniform(-0.25, 0.25) for _ in range(3))
        return (biases[0], biases[1], biases[2]), 0

    clean_idx = rng.randrange(3) if forced_clean_idx is None else forced_clean_idx
    sign = rng.choice((-1.0, 1.0))
    (p_lo, p_hi), (s_lo, s_hi) = _ROI_BIAS_RANGE[tone]
    other_indices = [k for k in range(3) if k != clean_idx]
    rng.shuffle(other_indices)
    biases_list = [0.0, 0.0, 0.0]
    biases_list[clean_idx] = rng.uniform(-0.30, 0.30)
    biases_list[other_indices[0]] = sign * rng.uniform(p_lo, p_hi)
    biases_list[other_indices[1]] = sign * rng.uniform(s_lo, s_hi)
    return (biases_list[0], biases_list[1], biases_list[2]), clean_idx


def _generate_subjects(
    rng: random.Random,
    n_subjects: int,
    regime: str,
) -> List[SubjectProfile]:
    if n_subjects % len(FITZPATRICK_STRATA) != 0:
        raise ValueError("n_subjects must be a multiple of 3 for balanced FST strata")

    has_roi_shift = regime in (
        "clean_steady_watch",
        "day4_lighting_seat_shift",
        "day5_person_swap",
        "insufficient_1day_cal",
    )
    uniform_offset = -4.0 if regime == "uniform_unidentifiable_offset" else 0.0

    subjects: List[SubjectProfile] = []
    for idx in range(n_subjects):
        person_id = f"P{idx + 1:03d}"
        tone = FITZPATRICK_STRATA[idx % len(FITZPATRICK_STRATA)]
        rest_hr = _clamp(rng.gauss(68.0, 9.0), 50.0, 96.0)
        act_shift = _clamp(rng.gauss(24.0, 7.5), 14.0, 46.0)
        rec_shift = _clamp(0.45 * act_shift + rng.gauss(2.0, 5.0), 2.0, 34.0)

        roi_biases, clean_idx = _make_roi_biases(
            rng,
            tone,
            has_roi_shift=has_roi_shift,
            uniform_offset=uniform_offset,
        )

        # Person B profile for Day-5 person/seat swap: distinct clean ROI & HR
        swap_clean_idx = (clean_idx + rng.choice((1, 2))) % 3
        swap_rest_hr = _clamp(rng.gauss(70.0, 9.0), 50.0, 96.0)
        swap_biases, _ = _make_roi_biases(
            rng,
            tone,
            has_roi_shift=True,
            forced_clean_idx=swap_clean_idx,
        )

        subjects.append(
            SubjectProfile(
                person_id=person_id,
                tone=tone,
                rest_hr=rest_hr,
                activity_shift=act_shift,
                recovery_shift=rec_shift,
                roi_biases=roi_biases,
                clean_roi_idx=clean_idx,
                base_noise_sd=_BASE_NOISE_SD[tone],
                swap_partner_rest_hr=swap_rest_hr,
                swap_partner_roi_biases=swap_biases,
                swap_partner_clean_roi_idx=swap_clean_idx,
            )
        )
    return subjects


def _day_roi_biases(
    subj: SubjectProfile,
    regime: str,
    day: int,
    rng: random.Random,
) -> Tuple[float, float, float]:
    """Return active per-ROI optical biases for subject on given day."""
    if regime == "day5_person_swap" and day >= 5:
        return subj.swap_partner_roi_biases

    if regime == "day4_lighting_seat_shift" and day >= 4:
        # Lighting angle + seat distance shift flips glare onto the previously clean ROI
        # and relieves one of the previously biased ROIs.
        b = list(subj.roi_biases)
        clean_idx = subj.clean_roi_idx
        other = [k for k in range(3) if k != clean_idx]
        # Determine dominant sign from the biased ROIs and flip glare strongly onto clean_idx
        old_sign = 1.0 if (b[other[0]] + b[other[1]]) >= 0.0 else -1.0
        new_sign = -old_sign
        shifted = [0.0, 0.0, 0.0]
        shifted[clean_idx] = new_sign * rng.uniform(5.8, 7.6)
        shifted[other[0]] = rng.uniform(-0.35, 0.35)
        shifted[other[1]] = new_sign * rng.uniform(2.8, 4.4)
        return (shifted[0], shifted[1], shifted[2])

    return subj.roi_biases


def simulate_cohort(
    seed: int,
    regime: str,
    *,
    n_subjects: int = 30,
) -> CohortData:
    """Simulate a 7-day longitudinal cohort for one seed and locked stress regime."""
    if regime not in REGIME_ORDER:
        raise ValueError(f"Unknown regime: {regime}")

    # Deterministic per-(seed, regime) PRNG so each regime has reproducible draws
    regime_idx = REGIME_ORDER.index(regime)
    rng = random.Random(seed * 1009 + regime_idx * 97 + 13)
    subjects = _generate_subjects(rng, n_subjects, regime)

    cal_windows: List[WindowSample] = []
    test_windows: List[WindowSample] = []

    cal_days: Tuple[int, ...] = (1,) if regime == "insufficient_1day_cal" else CALIBRATION_DAYS

    for subj in subjects:
        # Pre-draw subject-level Day-4 shifted lighting biases so Days 4-7 share the new room setup
        day4_shifted_biases = (
            _day_roi_biases(subj, "day4_lighting_seat_shift", 4, rng)
            if regime == "day4_lighting_seat_shift"
            else subj.roi_biases
        )

        # --- Calibration Days (Days 1-2, or Day 1 only for insufficient_1day_cal) ---
        for day in cal_days:
            circ_shift = rng.gauss(0.0, 3.2)
            light_idx = rng.gauss(0.0, 1.0)
            seat_idx = rng.gauss(0.0, 1.0)
            bg_idx = rng.gauss(0.0, 1.0)
            env_noise_mult = 1.0 + 0.08 * abs(light_idx) + 0.06 * abs(seat_idx)
            env_roi_jitter = (
                0.28 * light_idx + 0.15 * bg_idx,
                -0.22 * light_idx + 0.18 * bg_idx,
                0.15 * seat_idx - 0.18 * bg_idx,
            )

            # Determine Watch corruption slots for 20% spike/dropout regime
            # Exactly 2 corrupted windows per 12-window calibration (~16.7%-25%, mean 20%)
            # Use probabilistic 20% per window with cadence-lock spikes (70%) & dropouts (30%)
            prev_true_hr: Optional[float] = None
            watch_lag_state: Optional[float] = None

            # Ramp profile for unaligned 8s Watch workout lag regime
            ramp_steps = (0.0, 7.5, 15.5, 23.5, 31.0, 38.5) if regime == "unaligned_watch_lag" else (0.0,) * WINDOWS_PER_DAY

            for slot in range(WINDOWS_PER_DAY):
                base_hr = subj.rest_hr + circ_shift + ramp_steps[slot]
                true_bpm = _clamp(base_hr + rng.gauss(0.0, 1.1), 42.0, 190.0)
                ref_bpm = _clamp(true_bpm + rng.gauss(0.0, 0.7), 38.0, 195.0)

                roi_bpms_list: List[float] = []
                roi_quals_list: List[float] = []
                for k in range(3):
                    roi_sd = subj.base_noise_sd * env_noise_mult
                    est_k = _clamp(
                        true_bpm + subj.roi_biases[k] + env_roi_jitter[k] + rng.gauss(0.0, roi_sd),
                        30.0,
                        220.0,
                    )
                    bias_pen = 0.03 * abs(subj.roi_biases[k])
                    q_k = _clamp(0.86 - bias_pen - 0.04 * abs(seat_idx) + rng.gauss(0.0, 0.04), 0.35, 0.98)
                    roi_bpms_list.append(est_k)
                    roi_quals_list.append(q_k)

                roi_bpms = (roi_bpms_list[0], roi_bpms_list[1], roi_bpms_list[2])
                roi_quals = (roi_quals_list[0], roi_quals_list[1], roi_quals_list[2])
                pop_bpm = math.fsum(roi_bpms) / 3.0
                quality = math.fsum(roi_quals) / 3.0

                # Consumer Watch observation during calibration
                watch_bpm: Optional[float]
                if regime == "biased_watch_dark_skin":
                    w_bias = 4.0 if subj.tone == "V-VI" else 0.0
                    w_sd = 1.6 if subj.tone == "V-VI" else 1.25
                    watch_bpm = _clamp(true_bpm + w_bias + rng.gauss(0.0, w_sd), 35.0, 210.0)
                elif regime == "unaligned_watch_lag":
                    # 8 s first-order exponential workout lag over 20 s step:
                    # alpha = 1 - exp(-20/8) ≈ 0.918 over full 20s, but effective
                    # window-average lag for an 8 s delayed wrist sensor on a linear ramp
                    # is -tau * dHR/dt = -(8/20) * delta_HR ≈ -0.40 * delta_HR (~ -3.2 to -4.0 BPM)
                    if prev_true_hr is None:
                        watch_lag_state = true_bpm
                    else:
                        lag_shift = -0.45 * (true_bpm - prev_true_hr)
                        watch_lag_state = true_bpm + lag_shift
                    watch_bpm = _clamp(watch_lag_state + rng.gauss(0.0, 1.3), 35.0, 210.0)
                elif regime == "watch_spike_corruption":
                    u = rng.random()
                    if u < 0.06:
                        # Watch dropout
                        watch_bpm = None
                    elif u < 0.20:
                        # Motion/cadence-lock spike (+20..30 BPM predominantly positive)
                        spike_sign = 1.0 if rng.random() < 0.85 else -1.0
                        spike_mag = rng.uniform(20.0, 30.0)
                        watch_bpm = _clamp(true_bpm + spike_sign * spike_mag + rng.gauss(0.0, 1.3), 35.0, 215.0)
                    else:
                        watch_bpm = _clamp(true_bpm + rng.gauss(0.0, 1.25), 35.0, 210.0)
                else:
                    watch_bpm = _clamp(true_bpm + rng.gauss(0.0, 1.25), 35.0, 210.0)

                prev_true_hr = true_bpm
                state = "activity" if (regime == "unaligned_watch_lag" and slot >= 2) else "rest"
                cal_windows.append(
                    WindowSample(
                        person_id=subj.person_id,
                        tone=subj.tone,
                        day=day,
                        slot=slot,
                        start_s=slot * WINDOW_DURATION_S,
                        duration_s=WINDOW_DURATION_S,
                        role="calibration",
                        state=state,
                        roi_bpms=roi_bpms,
                        roi_qualities=roi_quals,
                        pop_bpm=pop_bpm,
                        quality=quality,
                        watch_bpm=watch_bpm,
                        reference_bpm=ref_bpm,
                        true_bpm=true_bpm,
                        lighting_index=light_idx,
                        seat_distance_index=seat_idx,
                        background_index=bg_idx,
                    )
                )

        # --- Unseen Future Test Days (Days 3-7) ---
        for day in TEST_DAYS:
            circ_shift = rng.gauss(0.0, 3.2)
            light_idx = rng.gauss(0.0, 1.0)
            seat_idx = rng.gauss(0.0, 1.0)
            bg_idx = rng.gauss(0.0, 1.0)

            if regime == "day4_lighting_seat_shift" and day >= 4:
                active_biases = day4_shifted_biases
                light_idx += 2.2
                seat_idx += 1.6
            elif regime == "day5_person_swap" and day >= 5:
                active_biases = subj.swap_partner_roi_biases
            else:
                active_biases = subj.roi_biases

            active_rest_hr = (
                subj.swap_partner_rest_hr
                if (regime == "day5_person_swap" and day >= 5)
                else subj.rest_hr
            )

            env_noise_mult = 1.0 + 0.08 * abs(light_idx) + 0.05 * abs(seat_idx)
            env_roi_jitter = (
                0.25 * light_idx + 0.14 * bg_idx,
                -0.20 * light_idx + 0.16 * bg_idx,
                0.14 * seat_idx - 0.16 * bg_idx,
            )

            # 6 windows per test day: 2 rest -> 2 activity -> 2 recovery
            plan: Tuple[Tuple[str, float, float], ...] = (
                ("rest", 0.0, 1.1),
                ("rest", 0.0, 1.1),
                ("activity", subj.activity_shift, 1.4),
                ("activity", subj.activity_shift + rng.gauss(0.0, 1.2), 1.4),
                ("recovery", subj.recovery_shift + 1.5, 1.3),
                ("recovery", subj.recovery_shift - 1.5, 1.3),
            )

            for slot, (state, shift, jitter_sd) in enumerate(plan):
                true_bpm = _clamp(active_rest_hr + circ_shift + shift + rng.gauss(0.0, jitter_sd), 42.0, 195.0)
                ref_bpm = _clamp(true_bpm + rng.gauss(0.0, 0.7), 38.0, 200.0)

                roi_bpms_list = []
                roi_quals_list = []
                for k in range(3):
                    roi_sd = subj.base_noise_sd * env_noise_mult
                    est_k = _clamp(
                        true_bpm + active_biases[k] + env_roi_jitter[k] + rng.gauss(0.0, roi_sd),
                        30.0,
                        220.0,
                    )
                    bias_pen = 0.03 * abs(active_biases[k])
                    q_k = _clamp(0.86 - bias_pen - 0.03 * abs(seat_idx) + rng.gauss(0.0, 0.04), 0.35, 0.98)
                    roi_bpms_list.append(est_k)
                    roi_quals_list.append(q_k)

                roi_bpms = (roi_bpms_list[0], roi_bpms_list[1], roi_bpms_list[2])
                roi_quals = (roi_quals_list[0], roi_quals_list[1], roi_quals_list[2])
                pop_bpm = math.fsum(roi_bpms) / 3.0
                quality = math.fsum(roi_quals) / 3.0

                # Sparse resting check-in Watch reading on Day-N rest windows only
                # (Never exposes reference_bpm; under biased_watch_dark_skin, Watch keeps its +4 BPM bias!)
                if state == "rest":
                    w_bias = 4.0 if (regime == "biased_watch_dark_skin" and subj.tone == "V-VI") else 0.0
                    watch_bpm = _clamp(true_bpm + w_bias + rng.gauss(0.0, 1.3), 35.0, 210.0)
                else:
                    watch_bpm = None

                test_windows.append(
                    WindowSample(
                        person_id=subj.person_id,
                        tone=subj.tone,
                        day=day,
                        slot=slot,
                        start_s=slot * WINDOW_DURATION_S,
                        duration_s=WINDOW_DURATION_S,
                        role="test",
                        state=state,
                        roi_bpms=roi_bpms,
                        roi_qualities=roi_quals,
                        pop_bpm=pop_bpm,
                        quality=quality,
                        watch_bpm=watch_bpm,
                        reference_bpm=ref_bpm,
                        true_bpm=true_bpm,
                        lighting_index=light_idx,
                        seat_distance_index=seat_idx,
                        background_index=bg_idx,
                    )
                )

    return CohortData(
        seed=seed,
        regime=regime,
        subjects=tuple(subjects),
        calibration_windows=tuple(cal_windows),
        test_windows=tuple(test_windows),
    )
