"""Seeded prospective synthetic evaluation for experiments/support/multisource/.

Runs strictly single-threaded in pure Python 3.9+ standard library. Evaluates the four
locked multi-source correlation policies from docs/wearables.md across Apple Watch
(5 s workout vs 30 s desk), Oura Ring (60 s workout/live vs ~300 s daytime), mixed
Apple Health / Google Health Connect exports with 1-4 BPM inter-device offsets, delayed
cloud sync arrival, deduplication/fault injection, and single-threaded runtime/RSS.
"""
from __future__ import annotations

import collections
import dataclasses
import json
import math
import pathlib
import random
import resource
import statistics
import sys
import time

_THIS_DIR = pathlib.Path(__file__).resolve().parent
_SUPPORT_DIR = _THIS_DIR.parent
if str(_SUPPORT_DIR) not in sys.path:
    sys.path.insert(0, str(_SUPPORT_DIR))

from multisource import correlator as mc
import steady_gate as sg
import support as s

SITTING_SIGMA, MOVING_SIGMA = (
    5.0 / statistics.NormalDist().inv_cdf((1.0 + share) / 2.0) for share in (0.98, 0.91)
)
OK_CLOCK = sg.ClockState(status="ok", uncertainty_s=0.05, age_s=10.0)
STEADY_PULSE = s.stairs(70, [])

OURA_SUPPORTS = (
    s.Support("10 s before", 10, 0),
    s.Support("30 s before", 30, 0),
    s.Support("60 s before", 60, 0),
)
OURA_DAYTIME_SUPPORT = s.Support("60 s before", 60, 0)

CHANGING_HISTORIES = {
    "recovery_tau_30s": s.recovery(70, 40, 30),
    "recovery_tau_60s": s.recovery(70, 40, 60),
    "recovery_tau_120s": s.recovery(70, 40, 120),
    "ramp_0.3_bpm_s": s.ramp(70, 0.3, 60),
    "step_15_bpm": s.stairs(70, [(60, 15)]),
}

DEVICE_MODES = (
    "apple_watch_workout_5s",
    "apple_watch_desk_30s",
    "oura_ring_workout_60s",
    "oura_ring_daytime_300s",
)

OFFSETS_BPM = (1.0, 2.0, 3.0, 4.0)
SESSION_START = 0.0
SESSION_END = 300.0
SESSION_WINDOWS_20S = [sg.WindowSpec(float(t), float(t + 20)) for t in range(0, 300, 20)]


def _sample_times(
    start: float,
    stop: float,
    cadence: float,
    rng: random.Random | None,
    jitter: float,
    *,
    dropout_prob: float = 0.0,
) -> list[float]:
    times: list[float] = []
    t = start
    while t <= stop:
        if dropout_prob > 0.0 and rng is not None and rng.random() < dropout_prob:
            t += cadence
            continue
        jt = rng.uniform(-jitter, jitter) if (rng is not None and jitter > 0.0) else 0.0
        times.append(t + jt)
        t += cadence
    times.sort()
    return times


def _synth_health_samples(
    pulse: s.Pulse,
    support: s.Support,
    times: list[float],
    *,
    source_id: str,
    store: str = "apple_health",
    device_model: str = "",
    sigma: float = SITTING_SIGMA,
    offset_bpm: float = 0.0,
    rng: random.Random | None = None,
    arrival_delay_s: float | None = None,
    fixed_arrival_s: float | None = None,
    cadence_hint_s: float | None = None,
) -> list[mc.HealthSample]:
    out: list[mc.HealthSample] = []
    for idx, t in enumerate(times):
        base = pulse.mean(t - support.back, t + support.ahead) + offset_bpm
        err = rng.gauss(0.0, sigma) if (sigma > 0.0 and rng is not None) else 0.0
        bpm = max(25.0, min(250.0, base + err))
        if fixed_arrival_s is not None:
            arr = fixed_arrival_s
        elif arrival_delay_s is not None:
            arr = t + arrival_delay_s
        else:
            arr = None
        out.append(
            mc.HealthSample(
                timestamp_s=t,
                bpm=bpm,
                source_id=source_id,
                store=store,
                device_model=device_model,
                cadence_hint_s=cadence_hint_s,
                arrival_s=arr,
                sample_id=f"{source_id}:{idx}:{round(t, 3)}",
            )
        )
    return out


def _generate_mode_stream(
    mode: str,
    pulse: s.Pulse,
    rng: random.Random,
    *,
    sigma: float = SITTING_SIGMA,
    offset_bpm: float = 0.0,
    start_s: float = -60.0,
    stop_s: float = 360.0,
    store: str = "apple_health",
    source_id_override: str | None = None,
    arrival_delay_s: float | None = None,
    fixed_arrival_s: float | None = None,
    support_override: s.Support | None = None,
) -> list[mc.HealthSample]:
    if mode == "apple_watch_workout_5s":
        sup = support_override or rng.choice(s.ALLOWED)
        times = _sample_times(start_s + rng.uniform(0.0, 5.0), stop_s, 5.0, rng, 0.4)
        return _synth_health_samples(
            pulse,
            sup,
            times,
            source_id=source_id_override or "apple_watch_workout",
            store=store,
            device_model="Apple Watch Series 12",
            sigma=sigma,
            offset_bpm=offset_bpm,
            rng=rng,
            arrival_delay_s=arrival_delay_s,
            fixed_arrival_s=fixed_arrival_s,
            cadence_hint_s=5.0,
        )
    if mode == "apple_watch_desk_30s":
        sup = support_override or rng.choice(s.ALLOWED)
        times = _sample_times(start_s + rng.uniform(0.0, 30.0), stop_s, 30.0, rng, 0.5)
        return _synth_health_samples(
            pulse,
            sup,
            times,
            source_id=source_id_override or "apple_watch_desk",
            store=store,
            device_model="Apple Watch Series 12",
            sigma=sigma,
            offset_bpm=offset_bpm,
            rng=rng,
            arrival_delay_s=arrival_delay_s,
            fixed_arrival_s=fixed_arrival_s,
            cadence_hint_s=30.0,
        )
    if mode == "oura_ring_workout_60s":
        sup = support_override or rng.choice(OURA_SUPPORTS)
        times = _sample_times(start_s + rng.uniform(0.0, 60.0), stop_s, 60.0, rng, 1.0)
        return _synth_health_samples(
            pulse,
            sup,
            times,
            source_id=source_id_override or "oura_ring_workout",
            store=store,
            device_model="Oura Ring 4",
            sigma=sigma,
            offset_bpm=offset_bpm,
            rng=rng,
            arrival_delay_s=arrival_delay_s,
            fixed_arrival_s=fixed_arrival_s,
            cadence_hint_s=60.0,
        )
    if mode == "oura_ring_daytime_300s":
        sup = support_override or OURA_DAYTIME_SUPPORT
        # Start anchor uniformly in [-300, 0] + 300 s grid so 0 or 1 (rarely 2) reading falls in [0, 300].
        times = _sample_times(
            -300.0 + rng.uniform(0.0, 300.0),
            600.0,
            300.0,
            rng,
            15.0,
            dropout_prob=0.15,
        )
        return _synth_health_samples(
            pulse,
            sup,
            times,
            source_id=source_id_override or "oura_ring_daytime",
            store=store,
            device_model="Oura Ring 4",
            sigma=sigma,
            offset_bpm=offset_bpm,
            rng=rng,
            arrival_delay_s=arrival_delay_s,
            fixed_arrival_s=fixed_arrival_s,
            cadence_hint_s=300.0,
        )
    raise ValueError(f"Unknown device mode: {mode}")


class _MetricBucket:
    def __init__(self) -> None:
        self.total = 0
        self.labelled = 0
        self.steady_labelled = 0
        self.coarse_labelled = 0
        self.coarse_unverified_steadiness = 0
        self.wrong_gt2 = 0
        self.wrong_gt5 = 0
        self.sum_abs_err = 0.0
        self.sum_sq_err = 0.0
        self.worst_abs_err = 0.0
        self.statuses: collections.Counter[str] = collections.Counter()

    def add_label(
        self,
        status: str,
        label_bpm: float | None,
        true_bpm: float,
        *,
        steadiness_verified: bool = True,
    ) -> None:
        self.total += 1
        self.statuses[status] += 1
        if status in (mc.STATUS_STEADY_WINDOW, mc.STATUS_COARSE_SESSION) and label_bpm is not None:
            self.labelled += 1
            if status == mc.STATUS_STEADY_WINDOW:
                self.steady_labelled += 1
            else:
                self.coarse_labelled += 1
                if not steadiness_verified:
                    self.coarse_unverified_steadiness += 1
            err = abs(label_bpm - true_bpm)
            self.sum_abs_err += err
            self.sum_sq_err += err * err
            if err > self.worst_abs_err:
                self.worst_abs_err = err
            if err > 2.0 + 1e-9:
                self.wrong_gt2 += 1
            if err > 5.0 + 1e-9:
                self.wrong_gt5 += 1

    def merge(self, other: _MetricBucket) -> None:
        self.total += other.total
        self.labelled += other.labelled
        self.steady_labelled += other.steady_labelled
        self.coarse_labelled += other.coarse_labelled
        self.coarse_unverified_steadiness += other.coarse_unverified_steadiness
        self.wrong_gt2 += other.wrong_gt2
        self.wrong_gt5 += other.wrong_gt5
        self.sum_abs_err += other.sum_abs_err
        self.sum_sq_err += other.sum_sq_err
        self.worst_abs_err = max(self.worst_abs_err, other.worst_abs_err)
        self.statuses.update(other.statuses)

    def summary(self) -> dict[str, object]:
        cov = (self.labelled / self.total) if self.total else 0.0
        w2 = (self.wrong_gt2 / self.labelled) if self.labelled else 0.0
        w5 = (self.wrong_gt5 / self.labelled) if self.labelled else 0.0
        mae = (self.sum_abs_err / self.labelled) if self.labelled else 0.0
        rmse = math.sqrt(self.sum_sq_err / self.labelled) if self.labelled else 0.0
        return {
            "total": self.total,
            "labelled": self.labelled,
            "steady_labelled": self.steady_labelled,
            "coarse_labelled": self.coarse_labelled,
            "coarse_unverified_steadiness": self.coarse_unverified_steadiness,
            "coverage_rate": round(cov, 6),
            "abstention_rate": round(1.0 - cov, 6),
            "wrong_gt2_count": self.wrong_gt2,
            "wrong_gt2_rate": round(w2, 6),
            "wrong_gt5_count": self.wrong_gt5,
            "wrong_gt5_rate": round(w5, 6),
            "mae_bpm": round(mae, 4),
            "rmse_bpm": round(rmse, 4),
            "worst_abs_err_bpm": round(self.worst_abs_err, 4),
            "status_counts": dict(sorted(self.statuses.items())),
        }


def eval_m1_steady_single_source() -> dict[str, object]:
    """M1: Clean steady sitting across all 4 device modes (window-level & session-level)."""
    by_mode: dict[str, object] = {}
    true_sess = STEADY_PULSE.mean(SESSION_START, SESSION_END)

    for mode in DEVICE_MODES:
        win_b = {p: _MetricBucket() for p in mc.POLICIES}
        sess_b = {p: _MetricBucket() for p in mc.POLICIES}
        sessions_with_in_sample = 0

        for seed in range(200):
            rng = random.Random(f"m1/{mode}/{seed}")
            samples = _generate_mode_stream(mode, STEADY_PULSE, rng, sigma=SITTING_SIGMA)
            has_in = any(SESSION_START <= x.timestamp_s <= SESSION_END for x in samples)
            if has_in:
                sessions_with_in_sample += 1

            for policy in mc.POLICIES:
                res = mc.correlate_session(
                    SESSION_START,
                    SESSION_END,
                    samples,
                    windows=SESSION_WINDOWS_20S,
                    policy=policy,
                    clock=OK_CLOCK,
                )
                for w in res.windows:
                    win_b[policy].add_label(w.status, w.label_bpm, STEADY_PULSE.mean(w.start_s, w.end_s))
                sess_b[policy].add_label(
                    res.status,
                    res.session_mean_bpm,
                    true_sess,
                    steadiness_verified=res.steadiness_verified,
                )

        by_mode[mode] = {
            "sessions_total": 200,
            "sessions_with_in_sample": sessions_with_in_sample,
            "window_20s": {p: win_b[p].summary() for p in mc.POLICIES},
            "session_300s": {p: sess_b[p].summary() for p in mc.POLICIES},
        }
    return by_mode


def eval_m2_changing_single_source() -> dict[str, object]:
    """M2: Seated recovery after walking, ramps, and steps across all 4 device modes."""
    by_mode: dict[str, object] = {}

    for mode in DEVICE_MODES:
        win_b = {p: _MetricBucket() for p in mc.POLICIES}
        sess_b = {p: _MetricBucket() for p in mc.POLICIES}
        by_hist: dict[str, object] = {}

        for hname, pulse in CHANGING_HISTORIES.items():
            h_win = {p: _MetricBucket() for p in mc.POLICIES}
            h_sess = {p: _MetricBucket() for p in mc.POLICIES}
            true_sess = pulse.mean(SESSION_START, SESSION_END)

            for seed in range(40):
                rng = random.Random(f"m2/{mode}/{hname}/{seed}")
                samples = _generate_mode_stream(mode, pulse, rng, sigma=SITTING_SIGMA)
                for policy in mc.POLICIES:
                    res = mc.correlate_session(
                        SESSION_START,
                        SESSION_END,
                        samples,
                        windows=SESSION_WINDOWS_20S,
                        policy=policy,
                        clock=OK_CLOCK,
                    )
                    for w in res.windows:
                        true_w = pulse.mean(w.start_s, w.end_s)
                        win_b[policy].add_label(w.status, w.label_bpm, true_w)
                        h_win[policy].add_label(w.status, w.label_bpm, true_w)
                    sess_b[policy].add_label(
                        res.status,
                        res.session_mean_bpm,
                        true_sess,
                        steadiness_verified=res.steadiness_verified,
                    )
                    h_sess[policy].add_label(
                        res.status,
                        res.session_mean_bpm,
                        true_sess,
                        steadiness_verified=res.steadiness_verified,
                    )

            by_hist[hname] = {
                "window_20s": {p: h_win[p].summary() for p in mc.POLICIES},
                "session_300s": {p: h_sess[p].summary() for p in mc.POLICIES},
            }

        by_mode[mode] = {
            "window_20s": {p: win_b[p].summary() for p in mc.POLICIES},
            "session_300s": {p: sess_b[p].summary() for p in mc.POLICIES},
            "by_history": by_hist,
        }
    return by_mode


def _oura_hit_flags(
    windows: list[sg.WindowSpec],
    oura_times: list[float],
    *,
    bracket_pre: float = 25.0,
    bracket_post: float = 35.0,
) -> tuple[list[bool], list[bool]]:
    in_window: list[bool] = []
    in_bracket: list[bool] = []
    for w in windows:
        in_window.append(any(w.start_s <= t <= w.end_s for t in oura_times))
        in_bracket.append(any(w.start_s - bracket_pre <= t <= w.end_s + bracket_post for t in oura_times))
    return in_window, in_bracket


def eval_m3_mixed_watch5s_oura() -> dict[str, object]:
    """M3: Mixed Apple Watch 5 s + Oura Ring (300 s daytime & 60 s workout) Apple Health exports."""
    # M3a: Steady sitting, Watch 5 s + Oura 300 s (offsets 1..4 BPM), provenance preserved.
    m3a_clean = {p: _MetricBucket() for p in mc.POLICIES}
    m3a_clean_win_hit = {p: _MetricBucket() for p in mc.POLICIES}
    m3a_clean_brk_hit = {p: _MetricBucket() for p in mc.POLICIES}
    m3a_mixed_all = {p: _MetricBucket() for p in mc.POLICIES}
    m3a_mixed_win_hit = {p: _MetricBucket() for p in mc.POLICIES}
    m3a_mixed_brk_hit = {p: _MetricBucket() for p in mc.POLICIES}
    m3a_by_offset: dict[str, object] = {}

    for offset in OFFSETS_BPM:
        off_all = {p: _MetricBucket() for p in mc.POLICIES}
        off_win_hit = {p: _MetricBucket() for p in mc.POLICIES}
        off_brk_hit = {p: _MetricBucket() for p in mc.POLICIES}
        off_clean = {p: _MetricBucket() for p in mc.POLICIES}
        off_clean_win_hit = {p: _MetricBucket() for p in mc.POLICIES}
        off_clean_brk_hit = {p: _MetricBucket() for p in mc.POLICIES}

        for seed in range(60):
            rng_w = random.Random(f"m3a/watch/{offset}/{seed}")
            rng_o = random.Random(f"m3a/oura/{offset}/{seed}")
            watch = _generate_mode_stream("apple_watch_workout_5s", STEADY_PULSE, rng_w, sigma=SITTING_SIGMA)
            # Ensure at least one Oura daytime reading lands inside [0, 300] s for crisp hit quantification.
            t_oura = rng_o.uniform(10.0, 290.0)
            oura_times = [t_oura - 300.0, t_oura, t_oura + 300.0]
            oura = _synth_health_samples(
                STEADY_PULSE,
                OURA_DAYTIME_SUPPORT,
                oura_times,
                source_id="oura_ring_daytime",
                store="apple_health",
                device_model="Oura Ring 4",
                sigma=SITTING_SIGMA,
                offset_bpm=offset,
                rng=rng_o,
                cadence_hint_s=300.0,
            )
            mixed = watch + oura
            win_hits, brk_hits = _oura_hit_flags(SESSION_WINDOWS_20S, oura_times)

            for policy in mc.POLICIES:
                res_clean = mc.correlate_session(
                    SESSION_START, SESSION_END, watch, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                res_mixed = mc.correlate_session(
                    SESSION_START, SESSION_END, mixed, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                for idx, (wc, wm) in enumerate(zip(res_clean.windows, res_mixed.windows)):
                    true_w = STEADY_PULSE.mean(wc.start_s, wc.end_s)
                    m3a_clean[policy].add_label(wc.status, wc.label_bpm, true_w)
                    off_clean[policy].add_label(wc.status, wc.label_bpm, true_w)
                    m3a_mixed_all[policy].add_label(wm.status, wm.label_bpm, true_w)
                    off_all[policy].add_label(wm.status, wm.label_bpm, true_w)
                    if win_hits[idx]:
                        m3a_clean_win_hit[policy].add_label(wc.status, wc.label_bpm, true_w)
                        off_clean_win_hit[policy].add_label(wc.status, wc.label_bpm, true_w)
                        m3a_mixed_win_hit[policy].add_label(wm.status, wm.label_bpm, true_w)
                        off_win_hit[policy].add_label(wm.status, wm.label_bpm, true_w)
                    if brk_hits[idx]:
                        m3a_clean_brk_hit[policy].add_label(wc.status, wc.label_bpm, true_w)
                        off_clean_brk_hit[policy].add_label(wc.status, wc.label_bpm, true_w)
                        m3a_mixed_brk_hit[policy].add_label(wm.status, wm.label_bpm, true_w)
                        off_brk_hit[policy].add_label(wm.status, wm.label_bpm, true_w)

        m3a_by_offset[f"+{int(offset)}bpm"] = {
            "clean_watch_only": {p: off_clean[p].summary() for p in mc.POLICIES},
            "clean_oura_in_20s_window": {p: off_clean_win_hit[p].summary() for p in mc.POLICIES},
            "clean_oura_in_80s_bracket": {p: off_clean_brk_hit[p].summary() for p in mc.POLICIES},
            "mixed_all_windows": {p: off_all[p].summary() for p in mc.POLICIES},
            "mixed_oura_in_20s_window": {p: off_win_hit[p].summary() for p in mc.POLICIES},
            "mixed_oura_in_80s_bracket": {p: off_brk_hit[p].summary() for p in mc.POLICIES},
        }

    # Exact paired error inflation summary for M3a (mixed minus clean Watch 5 s on the SAME windows).
    m3a_inflation: dict[str, dict[str, float]] = {}
    for p in mc.POLICIES:
        c_sum = m3a_clean[p].summary()
        cw_sum = m3a_clean_win_hit[p].summary()
        cb_sum = m3a_clean_brk_hit[p].summary()
        a_sum = m3a_mixed_all[p].summary()
        w_sum = m3a_mixed_win_hit[p].summary()
        b_sum = m3a_mixed_brk_hit[p].summary()
        m3a_inflation[p] = {
            "delta_mae_all_bpm": round(a_sum["mae_bpm"] - c_sum["mae_bpm"], 4),
            "delta_mae_oura_window_bpm": round(w_sum["mae_bpm"] - cw_sum["mae_bpm"], 4),
            "delta_mae_oura_bracket_bpm": round(b_sum["mae_bpm"] - cb_sum["mae_bpm"], 4),
            "delta_wrong_gt2_all_pp": round((a_sum["wrong_gt2_rate"] - c_sum["wrong_gt2_rate"]) * 100.0, 4),
            "delta_wrong_gt2_oura_window_pp": round((w_sum["wrong_gt2_rate"] - cw_sum["wrong_gt2_rate"]) * 100.0, 4),
            "delta_coverage_all_pp": round((a_sum["coverage_rate"] - c_sum["coverage_rate"]) * 100.0, 4),
            "delta_coverage_oura_bracket_pp": round((b_sum["coverage_rate"] - cb_sum["coverage_rate"]) * 100.0, 4),
        }

    # M3b: Seated recovery (tau=60 s), Watch 5 s + Oura 300 s (offsets 1..4 BPM).
    rec_pulse = s.recovery(70, 40, 60)
    m3b_clean = {p: _MetricBucket() for p in mc.POLICIES}
    m3b_mixed_all = {p: _MetricBucket() for p in mc.POLICIES}
    m3b_mixed_win_hit = {p: _MetricBucket() for p in mc.POLICIES}

    for offset in OFFSETS_BPM:
        for seed in range(40):
            rng_w = random.Random(f"m3b/watch/{offset}/{seed}")
            rng_o = random.Random(f"m3b/oura/{offset}/{seed}")
            watch = _generate_mode_stream("apple_watch_workout_5s", rec_pulse, rng_w, sigma=SITTING_SIGMA)
            t_oura = rng_o.uniform(15.0, 140.0)
            oura_times = [t_oura - 300.0, t_oura, t_oura + 300.0]
            oura = _synth_health_samples(
                rec_pulse,
                OURA_DAYTIME_SUPPORT,
                oura_times,
                source_id="oura_ring_daytime",
                store="apple_health",
                device_model="Oura Ring 4",
                sigma=SITTING_SIGMA,
                offset_bpm=offset,
                rng=rng_o,
                cadence_hint_s=300.0,
            )
            mixed = watch + oura
            win_hits, _ = _oura_hit_flags(SESSION_WINDOWS_20S, oura_times)

            for policy in mc.POLICIES:
                res_clean = mc.correlate_session(
                    SESSION_START, SESSION_END, watch, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                res_mixed = mc.correlate_session(
                    SESSION_START, SESSION_END, mixed, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                for idx, (wc, wm) in enumerate(zip(res_clean.windows, res_mixed.windows)):
                    true_w = rec_pulse.mean(wc.start_s, wc.end_s)
                    m3b_clean[policy].add_label(wc.status, wc.label_bpm, true_w)
                    m3b_mixed_all[policy].add_label(wm.status, wm.label_bpm, true_w)
                    if win_hits[idx]:
                        m3b_mixed_win_hit[policy].add_label(wm.status, wm.label_bpm, true_w)

    # M3c-1: Watch 5 s with 20 s wrist-motion dropout [100, 120] + Oura 300 s landing in gap (offsets 1..4 BPM).
    m3c_dropout_clean = {p: _MetricBucket() for p in mc.POLICIES}
    m3c_dropout_mixed = {p: _MetricBucket() for p in mc.POLICIES}
    m3c_dropout_gap_win = {p: _MetricBucket() for p in mc.POLICIES}

    for offset in OFFSETS_BPM:
        for seed in range(40):
            rng_w = random.Random(f"m3c_drop/watch/{offset}/{seed}")
            rng_o = random.Random(f"m3c_drop/oura/{offset}/{seed}")
            watch_full = _generate_mode_stream("apple_watch_workout_5s", STEADY_PULSE, rng_w, sigma=SITTING_SIGMA)
            watch_gap = [x for x in watch_full if not (100.0 <= x.timestamp_s <= 120.0)]
            t_oura = rng_o.uniform(104.0, 116.0)
            oura_times = [t_oura - 300.0, t_oura, t_oura + 300.0]
            oura = _synth_health_samples(
                STEADY_PULSE,
                OURA_DAYTIME_SUPPORT,
                oura_times,
                source_id="oura_ring_daytime",
                store="apple_health",
                device_model="Oura Ring 4",
                sigma=SITTING_SIGMA,
                offset_bpm=offset,
                rng=rng_o,
                cadence_hint_s=300.0,
            )
            mixed = watch_gap + oura
            for policy in mc.POLICIES:
                res_clean = mc.correlate_session(
                    SESSION_START, SESSION_END, watch_gap, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                res_mixed = mc.correlate_session(
                    SESSION_START, SESSION_END, mixed, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                for wc, wm in zip(res_clean.windows, res_mixed.windows):
                    true_w = STEADY_PULSE.mean(wc.start_s, wc.end_s)
                    m3c_dropout_clean[policy].add_label(wc.status, wc.label_bpm, true_w)
                    m3c_dropout_mixed[policy].add_label(wm.status, wm.label_bpm, true_w)
                    if abs(wm.start_s - 100.0) < 1e-6:
                        m3c_dropout_gap_win[policy].add_label(wm.status, wm.label_bpm, true_w)

    # M3c-2: Simultaneous Watch 5 s workout + Oura 60 s workout in Apple Health / Health Connect (offsets 1..4 BPM).
    m3c_60s_clean = {p: _MetricBucket() for p in mc.POLICIES}
    m3c_60s_mixed = {p: _MetricBucket() for p in mc.POLICIES}
    for offset in OFFSETS_BPM:
        for seed in range(40):
            rng_w = random.Random(f"m3c_60s/watch/{offset}/{seed}")
            rng_o = random.Random(f"m3c_60s/oura/{offset}/{seed}")
            watch = _generate_mode_stream("apple_watch_workout_5s", STEADY_PULSE, rng_w, sigma=SITTING_SIGMA)
            oura60 = _generate_mode_stream(
                "oura_ring_workout_60s", STEADY_PULSE, rng_o, sigma=SITTING_SIGMA, offset_bpm=offset
            )
            mixed = watch + oura60
            for policy in mc.POLICIES:
                res_clean = mc.correlate_session(
                    SESSION_START, SESSION_END, watch, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                res_mixed = mc.correlate_session(
                    SESSION_START, SESSION_END, mixed, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                )
                for wc, wm in zip(res_clean.windows, res_mixed.windows):
                    true_w = STEADY_PULSE.mean(wc.start_s, wc.end_s)
                    m3c_60s_clean[policy].add_label(wc.status, wc.label_bpm, true_w)
                    m3c_60s_mixed[policy].add_label(wm.status, wm.label_bpm, true_w)

    # M3d: Provenance-stripped mixed export, exact-duplicate replay, and same-tier conflict.
    rng_d = random.Random("m3d/stripped")
    watch_d = _generate_mode_stream("apple_watch_workout_5s", STEADY_PULSE, rng_d, sigma=SITTING_SIGMA)
    oura_d = _generate_mode_stream("oura_ring_daytime_300s", STEADY_PULSE, rng_d, sigma=SITTING_SIGMA, offset_bpm=3.0)
    stripped_mixed = [
        dataclasses.replace(x, source_id="apple_health") for x in (watch_d + oura_d)
    ]
    exact_dup_stream = watch_d + list(watch_d[:20])
    watch_tier1_b = [
        dataclasses.replace(x, source_id="workout_csv", bpm=x.bpm + 3.5, sample_id=f"alt:{i}")
        for i, x in enumerate(watch_d)
    ]
    same_tier_conflict_stream = watch_d + watch_tier1_b

    m3d_checks: dict[str, dict[str, object]] = {}
    for policy in mc.POLICIES:
        r_strip = mc.correlate_session(
            SESSION_START, SESSION_END, stripped_mixed, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
        )
        r_dup = mc.correlate_session(
            SESSION_START, SESSION_END, exact_dup_stream, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
        )
        r_conf = mc.correlate_session(
            SESSION_START, SESSION_END, same_tier_conflict_stream, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
        )
        m3d_checks[policy] = {
            "stripped_mixed_session_status": r_strip.status,
            "stripped_mixed_all_windows_withheld_mixed": all(
                w.status == mc.STATUS_MIXED_SOURCES for w in r_strip.windows
            ),
            "exact_duplicates_removed": r_dup.audit.exact_duplicates_removed,
            "same_tier_conflict_session_status": r_conf.status,
            "same_tier_conflict_withheld_mixed_windows": sum(
                1 for w in r_conf.windows if w.status == mc.STATUS_MIXED_SOURCES
            ),
        }

    return {
        "m3a_steady_watch5s_plus_oura300s": {
            "clean_watch_only": {p: m3a_clean[p].summary() for p in mc.POLICIES},
            "mixed_all_windows": {p: m3a_mixed_all[p].summary() for p in mc.POLICIES},
            "mixed_oura_in_20s_window": {p: m3a_mixed_win_hit[p].summary() for p in mc.POLICIES},
            "mixed_oura_in_80s_bracket": {p: m3a_mixed_brk_hit[p].summary() for p in mc.POLICIES},
            "error_inflation_vs_clean_watch": m3a_inflation,
            "by_offset": m3a_by_offset,
        },
        "m3b_recovery_watch5s_plus_oura300s": {
            "clean_watch_only": {p: m3b_clean[p].summary() for p in mc.POLICIES},
            "mixed_all_windows": {p: m3b_mixed_all[p].summary() for p in mc.POLICIES},
            "mixed_oura_in_20s_window": {p: m3b_mixed_win_hit[p].summary() for p in mc.POLICIES},
        },
        "m3c_watch5s_dropout_plus_oura300s": {
            "clean_watch_gap_only": {p: m3c_dropout_clean[p].summary() for p in mc.POLICIES},
            "mixed_all_windows": {p: m3c_dropout_mixed[p].summary() for p in mc.POLICIES},
            "mixed_dropout_window_100_120s": {p: m3c_dropout_gap_win[p].summary() for p in mc.POLICIES},
        },
        "m3c_watch5s_plus_oura60s_workout": {
            "clean_watch_only": {p: m3c_60s_clean[p].summary() for p in mc.POLICIES},
            "mixed_all_windows": {p: m3c_60s_mixed[p].summary() for p in mc.POLICIES},
        },
        "m3d_provenance_dedup_conflict": m3d_checks,
    }


def eval_m4_mixed_desk30s_oura() -> dict[str, object]:
    """M4: Mixed Apple Watch 30 s desk + Oura Ring (300 s daytime & 60 s workout)."""
    out: dict[str, object] = {}
    for label, pulse in (("steady", STEADY_PULSE), ("recovery_tau_60s", s.recovery(70, 40, 60))):
        win_b = {p: _MetricBucket() for p in mc.POLICIES}
        sess_b = {p: _MetricBucket() for p in mc.POLICIES}
        true_sess = pulse.mean(SESSION_START, SESSION_END)

        for offset in OFFSETS_BPM:
            for seed in range(30):
                rng_w = random.Random(f"m4/{label}/watch/{offset}/{seed}")
                rng_o = random.Random(f"m4/{label}/oura/{offset}/{seed}")
                watch30 = _generate_mode_stream("apple_watch_desk_30s", pulse, rng_w, sigma=SITTING_SIGMA)
                oura300 = _generate_mode_stream(
                    "oura_ring_daytime_300s", pulse, rng_o, sigma=SITTING_SIGMA, offset_bpm=offset
                )
                mixed = watch30 + oura300
                for policy in mc.POLICIES:
                    res = mc.correlate_session(
                        SESSION_START, SESSION_END, mixed, windows=SESSION_WINDOWS_20S, policy=policy, clock=OK_CLOCK
                    )
                    for w in res.windows:
                        win_b[policy].add_label(w.status, w.label_bpm, pulse.mean(w.start_s, w.end_s))
                    sess_b[policy].add_label(
                        res.status,
                        res.session_mean_bpm,
                        true_sess,
                        steadiness_verified=res.steadiness_verified,
                    )
        out[label] = {
            "window_20s": {p: win_b[p].summary() for p in mc.POLICIES},
            "session_300s": {p: sess_b[p].summary() for p in mc.POLICIES},
        }
    return out


def eval_m5_delayed_cloud_sync() -> dict[str, object]:
    """M5: Delayed cloud sync checkpoints & retroactive label-flip audit."""
    checkpoints = (300.0, 315.0, 340.0, 390.0, 600.0, 1800.0, 3600.0)
    settlement_s = 1800.0

    results_by_policy: dict[str, dict[str, object]] = {}
    for policy in mc.POLICIES:
        pending_before_ready = 0
        total_pre_ready_checks = 0
        window_flips = 0
        session_flips = 0
        oura_only_pending_ok = 0
        oura_only_total = 0

        for seed in range(40):
            rng_w = random.Random(f"m5/watch/{seed}")
            rng_o = random.Random(f"m5/oura/{seed}")
            # Scenario A: Watch 5 s arrives with 25 s relay lag (trailing bracket at t=335 arrives by t=360),
            # Oura Ring 300 s (+3.5 BPM offset) arrives via Oura Cloud webhook at t=1800 s.
            watch = _generate_mode_stream(
                "apple_watch_workout_5s",
                STEADY_PULSE,
                rng_w,
                sigma=SITTING_SIGMA,
                arrival_delay_s=25.0,
            )
            t_oura = rng_o.uniform(20.0, 280.0)
            oura = _synth_health_samples(
                STEADY_PULSE,
                OURA_DAYTIME_SUPPORT,
                [t_oura - 300.0, t_oura, t_oura + 300.0],
                source_id="oura_ring_daytime",
                store="oura_cloud",
                device_model="Oura Ring 4",
                sigma=SITTING_SIGMA,
                offset_bpm=3.5,
                rng=rng_o,
                fixed_arrival_s=1800.0,
                cadence_hint_s=300.0,
            )
            mixed = watch + oura

            settled_wins: dict[int, tuple[str, float | None]] = {}
            settled_sess: tuple[str, float | None] | None = None

            for as_of in checkpoints:
                res = mc.correlate_session(
                    SESSION_START,
                    SESSION_END,
                    mixed,
                    windows=SESSION_WINDOWS_20S,
                    policy=policy,
                    clock=OK_CLOCK,
                    as_of_s=as_of,
                    sync_settlement_s=settlement_s,
                )
                if as_of < 360.0:
                    total_pre_ready_checks += 1
                    if res.status == mc.STATUS_PENDING_SYNC:
                        pending_before_ready += 1

                if res.status != mc.STATUS_PENDING_SYNC:
                    cur_s = (res.status, round(res.session_mean_bpm, 6) if res.session_mean_bpm is not None else None)
                    if settled_sess is not None and settled_sess != cur_s:
                        session_flips += 1
                    settled_sess = cur_s

                for idx, w in enumerate(res.windows):
                    if w.status != mc.STATUS_PENDING_SYNC:
                        cur_w = (w.status, round(w.label_bpm, 6) if w.label_bpm is not None else None)
                        if idx in settled_wins and settled_wins[idx] != cur_w:
                            window_flips += 1
                        settled_wins[idx] = cur_w

            # Scenario B: Oura-only user where Oura Cloud arrives at t=1200 s (settlement 1800 s).
            oura_only = _synth_health_samples(
                STEADY_PULSE,
                OURA_DAYTIME_SUPPORT,
                [t_oura - 300.0, t_oura, t_oura + 300.0],
                source_id="oura_ring_daytime",
                store="oura_cloud",
                device_model="Oura Ring 4",
                sigma=SITTING_SIGMA,
                rng=rng_o,
                fixed_arrival_s=1200.0,
                cadence_hint_s=300.0,
            )
            oura_only_total += 1
            r_pre = mc.correlate_session(
                SESSION_START,
                SESSION_END,
                oura_only,
                windows=SESSION_WINDOWS_20S,
                policy=policy,
                clock=OK_CLOCK,
                as_of_s=600.0,
                sync_settlement_s=settlement_s,
            )
            r_post = mc.correlate_session(
                SESSION_START,
                SESSION_END,
                oura_only,
                windows=SESSION_WINDOWS_20S,
                policy=policy,
                clock=OK_CLOCK,
                as_of_s=1800.0,
                sync_settlement_s=settlement_s,
            )
            if r_pre.status == mc.STATUS_PENDING_SYNC and r_post.status != mc.STATUS_PENDING_SYNC:
                oura_only_pending_ok += 1

        results_by_policy[policy] = {
            "pre_ready_checks": total_pre_ready_checks,
            "pre_ready_pending_sync_count": pending_before_ready,
            "pre_ready_pending_sync_rate": round(pending_before_ready / total_pre_ready_checks, 6),
            "retroactive_window_flips": window_flips,
            "retroactive_session_flips": session_flips,
            "oura_only_pending_then_settled_rate": round(oura_only_pending_ok / oura_only_total, 6),
        }
    return results_by_policy


def eval_m6_transparency_audit() -> dict[str, object]:
    """M6: Dedup, conflict isolation, trace non-mutation, and JSON allow_nan=False audit."""
    trace = {
        "schema_version": 1,
        "decoder": "Pulse v0.4",
        "purpose": "local only",
        "camera_category": "Mac webcam",
        "windows": [
            {
                "start_s": float(t),
                "end_s": float(t + 20),
                "status": "withheld" if t == 40 else "accepted",
                "reasons": ["weak_peak"] if t == 40 else [],
                "quality": 0.2 if t == 40 else 0.88,
                "camera_bpm": None if t == 40 else 70.4,
                "watch": {"bpm": 71.0, "source": "relay", "provisional": True} if t % 40 == 0 else None,
            }
            for t in range(0, 300, 20)
        ],
    }
    trace_snapshot = json.dumps(trace, sort_keys=True)
    watch = [
        mc.HealthSample(float(t), 70.0, "apple_watch_workout", "apple_health", sample_id=f"w:{t}")
        for t in range(-40, 350, 5)
    ]
    # Exact duplicate + cross-source identical timestamp + invalid NaN/negative BPM.
    oura_same_ts = [mc.HealthSample(100.0, 73.5, "oura_ring_daytime", "apple_health", sample_id="o:100")]
    invalids = [
        mc.HealthSample(50.0, float("nan"), "apple_watch_workout"),
        mc.HealthSample(55.0, -5.0, "apple_watch_workout"),
        mc.HealthSample(60.0, 450.0, "apple_watch_workout"),
    ]
    dups = watch[:10]
    same_src_conflict = watch + [mc.HealthSample(100.0, 95.0, "apple_watch_workout", "apple_health")]
    unverified = [mc.HealthSample(float(t), 70.0, "mystery_band", "unknown") for t in range(-40, 350, 5)]

    checks: dict[str, dict[str, bool]] = {}
    for policy in (mc.POLICY_SOURCE_STRATIFIED, mc.POLICY_STRATIFIED_TIERED):
        # 1. Default clock=None fails closed.
        r_noclock = mc.correlate_session_trace(trace, watch, policy=policy)
        noclock_ok = r_noclock["multisource_session_correlation"]["status"] == mc.STATUS_STALE_CLOCK

        # 2. Clean mixed Watch + Oura (with exact duplicates, cross-source same timestamp, and invalid BPM).
        r_clean = mc.correlate_session_trace(
            trace, watch + dups + oura_same_ts + invalids, policy=policy, clock=OK_CLOCK
        )
        json_clean = bool(json.dumps(r_clean, allow_nan=False))
        no_mutation = json.dumps(trace, sort_keys=True) == trace_snapshot
        no_drops = len(r_clean["windows"]) == len(trace["windows"])
        no_relabel = all(
            a["status"] == b["status"]
            and a["camera_bpm"] == b["camera_bpm"]
            and a["watch"] == b["watch"]
            for a, b in zip(r_clean["windows"], trace["windows"])
        )
        audit = r_clean["multisource_session_correlation"]["audit"]
        dedup_ok = (
            audit["exact_duplicates_removed"] == 10
            and audit["invalid_samples"] == 3
            and audit["mixed_sources_detected"] is True
            and audit["same_source_conflicts"] == 0
        )

        # 3. Same-source conflicting timestamp rejected explicitly on overlapping windows.
        r_conf = mc.correlate_session_trace(trace, same_src_conflict, policy=policy, clock=OK_CLOCK)
        conf_ok = any(
            w["multisource_wearable"]["status"] == mc.STATUS_UNVERIFIED_SOURCE
            for w in r_conf["windows"]
        )

        # 4. Unverified source rejected explicitly.
        r_unver = mc.correlate_session_trace(trace, unverified, policy=policy, clock=OK_CLOCK)
        unver_ok = r_unver["multisource_session_correlation"]["status"] == mc.STATUS_UNVERIFIED_SOURCE

        checks[policy] = {
            "fail_closed_missing_clock": noclock_ok,
            "json_strict_finite": json_clean,
            "zero_input_mutation": no_mutation,
            "zero_silent_row_drops": no_drops,
            "zero_silent_relabeling": no_relabel,
            "exact_dedup_and_cross_source_same_ts": dedup_ok,
            "same_source_conflict_rejected": conf_ok,
            "unverified_source_rejected": unver_ok,
            "all_pass": all(
                (noclock_ok, json_clean, no_mutation, no_drops, no_relabel, dedup_ok, conf_ok, unver_ok)
            ),
        }
    return checks


def eval_m7_runtime_and_rss() -> dict[str, object]:
    """M7: Single-threaded wall-clock runtime and peak RSS for 100 mixed 5-min sessions."""
    rng = random.Random("m7/runtime")
    windows_1hz = [sg.WindowSpec(float(e - 20), float(e)) for e in range(20, 301)]
    datasets = []
    for i in range(100):
        w = _generate_mode_stream("apple_watch_workout_5s", STEADY_PULSE, rng, sigma=SITTING_SIGMA)
        o300 = _generate_mode_stream("oura_ring_daytime_300s", STEADY_PULSE, rng, sigma=SITTING_SIGMA, offset_bpm=2.5)
        o60 = _generate_mode_stream("oura_ring_workout_60s", STEADY_PULSE, rng, sigma=SITTING_SIGMA, offset_bpm=2.0)
        datasets.append(w + o300 + o60)

    by_policy: dict[str, object] = {}
    for policy in mc.POLICIES:
        t0 = time.perf_counter()
        total_wins = 0
        for ds in datasets:
            res = mc.correlate_session(
                SESSION_START, SESSION_END, ds, windows=windows_1hz, policy=policy, clock=OK_CLOCK
            )
            total_wins += len(res.windows)
        elapsed = time.perf_counter() - t0
        by_policy[policy] = {
            "sessions": 100,
            "total_1hz_windows": total_wins,
            "elapsed_s": round(elapsed, 4),
            "ms_per_5min_session": round(elapsed * 1000.0 / 100.0, 2),
            "passes_5s_gate": elapsed < 5.0,
        }

    raw_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_rss_mb = (raw_rss / (1024.0 * 1024.0)) if sys.platform == "darwin" else (raw_rss / 1024.0)
    return {
        "peak_rss_mb": round(peak_rss_mb, 2),
        "passes_500mb_rss_cap": peak_rss_mb < 500.0,
        "by_policy": by_policy,
    }


def _compute_gates(
    m1: dict[str, object],
    m2: dict[str, object],
    m3: dict[str, object],
    m4: dict[str, object],
    m5: dict[str, object],
    m6: dict[str, object],
    m7: dict[str, object],
) -> dict[str, dict[str, bool]]:
    gates: dict[str, dict[str, bool]] = {}
    for p in mc.POLICIES:
        # Gate M-A: Window safety among steady_window_provisional windows across M1, M2, M3a/b/c, M4.
        # Compute wrong >2 BPM and >5 BPM over all steady_window_provisional windows.
        win_sources = [
            m1["apple_watch_workout_5s"]["window_20s"][p],
            m1["apple_watch_desk_30s"]["window_20s"][p],
            m1["oura_ring_workout_60s"]["window_20s"][p],
            m1["oura_ring_daytime_300s"]["window_20s"][p],
            m2["apple_watch_workout_5s"]["window_20s"][p],
            m2["apple_watch_desk_30s"]["window_20s"][p],
            m2["oura_ring_workout_60s"]["window_20s"][p],
            m2["oura_ring_daytime_300s"]["window_20s"][p],
            m3["m3a_steady_watch5s_plus_oura300s"]["mixed_all_windows"][p],
            m3["m3b_recovery_watch5s_plus_oura300s"]["mixed_all_windows"][p],
            m3["m3c_watch5s_dropout_plus_oura300s"]["mixed_all_windows"][p],
            m3["m3c_watch5s_plus_oura60s_workout"]["mixed_all_windows"][p],
            m4["steady"]["window_20s"][p],
            m4["recovery_tau_60s"]["window_20s"][p],
        ]
        gate_a = all(
            (b["wrong_gt2_rate"] <= 0.02 and b["wrong_gt5_rate"] <= 0.001)
            for b in win_sources
        )

        # Gate M-B: 0.0% coarse promotion to 20 s steady_window_provisional.
        coarse_modes = ("apple_watch_desk_30s", "oura_ring_workout_60s", "oura_ring_daytime_300s")
        gate_b = all(
            m1[m]["window_20s"][p]["steady_labelled"] == 0
            and m2[m]["window_20s"][p]["steady_labelled"] == 0
            for m in coarse_modes
        )

        # Gate M-C: Watch 5 s yield >= 85% (wrong <= 2%) AND exact 0.000 BPM inflation / 0.0% yield drop on M3a.
        w5_m1 = m1["apple_watch_workout_5s"]["window_20s"][p]
        inf = m3["m3a_steady_watch5s_plus_oura300s"]["error_inflation_vs_clean_watch"][p]
        gate_c = (
            w5_m1["coverage_rate"] >= 0.85
            and w5_m1["wrong_gt2_rate"] <= 0.02
            and abs(inf["delta_mae_all_bpm"]) < 1e-9
            and abs(inf["delta_mae_oura_window_bpm"]) < 1e-9
            and abs(inf["delta_coverage_all_pp"]) < 1e-9
        )

        # Gate M-D: Coarse session-mean-only coverage & transient guard.
        d30_m1 = m1["apple_watch_desk_30s"]["session_300s"][p]
        o60_m1 = m1["oura_ring_workout_60s"]["session_300s"][p]
        o300_m1 = m1["oura_ring_daytime_300s"]["session_300s"][p]
        o300_in = m1["oura_ring_daytime_300s"]["sessions_with_in_sample"]
        d30_m2 = m2["apple_watch_desk_30s"]["session_300s"][p]
        o60_m2 = m2["oura_ring_workout_60s"]["session_300s"][p]

        d30_m2_trans_rate = d30_m2["status_counts"].get(mc.STATUS_TRANSIENT_HR, 0) / d30_m2["total"]
        o60_m2_trans_rate = o60_m2["status_counts"].get(mc.STATUS_TRANSIENT_HR, 0) / o60_m2["total"]

        gate_d = (
            d30_m1["coarse_labelled"] / d30_m1["total"] >= 0.90
            and d30_m1["wrong_gt2_rate"] <= 0.02
            and o60_m1["coarse_labelled"] / o60_m1["total"] >= 0.85
            and o60_m1["wrong_gt2_rate"] <= 0.05
            and o60_m1["wrong_gt5_rate"] <= 0.005
            and o300_m1["coarse_labelled"] == o300_in
            and o300_m1["coarse_unverified_steadiness"] == o300_in
            and d30_m2_trans_rate >= 0.90
            and o60_m2_trans_rate >= 0.90
            and d30_m2["wrong_gt5_rate"] <= 0.01
            and o60_m2["wrong_gt5_rate"] <= 0.01
        )

        # Gate M-E: Delayed sync stability + provenance transparency.
        s5 = m5[p]
        s3d = m3["m3d_provenance_dedup_conflict"][p]
        s6_ok = bool(m6.get(p, {}).get("all_pass", False))
        gate_e = (
            s5["pre_ready_pending_sync_rate"] == 1.0
            and s5["retroactive_window_flips"] == 0
            and s5["retroactive_session_flips"] == 0
            and s5["oura_only_pending_then_settled_rate"] == 1.0
            and s3d["stripped_mixed_session_status"] == mc.STATUS_MIXED_SOURCES
            and s3d["stripped_mixed_all_windows_withheld_mixed"] is True
            and s3d["exact_duplicates_removed"] == 20
            and s3d["same_tier_conflict_session_status"] == mc.STATUS_MIXED_SOURCES
            and s6_ok
        )

        # Gate M-F: Runtime < 5.0 s and peak RSS < 500 MB.
        gate_f = bool(m7["by_policy"][p]["passes_5s_gate"] and m7["passes_500mb_rss_cap"])

        gates[p] = {
            "gate_ma_window_safety": gate_a,
            "gate_mb_zero_coarse_window_promotion": gate_b,
            "gate_mc_watch5s_yield_and_zero_mixed_inflation": gate_c,
            "gate_md_coarse_session_coverage_and_transient_guard": gate_d,
            "gate_me_delayed_sync_and_transparency": gate_e,
            "gate_mf_single_thread_runtime_and_rss": gate_f,
            "all_gates_pass": all((gate_a, gate_b, gate_c, gate_d, gate_e, gate_f)),
        }
    return gates


def main() -> dict[str, object]:
    m1 = eval_m1_steady_single_source()
    m2 = eval_m2_changing_single_source()
    m3 = eval_m3_mixed_watch5s_oura()
    m4 = eval_m4_mixed_desk30s_oura()
    m5 = eval_m5_delayed_cloud_sync()
    m6 = eval_m6_transparency_audit()
    m7 = eval_m7_runtime_and_rss()
    gates = _compute_gates(m1, m2, m3, m4, m5, m6, m7)

    results = {
        "config": mc.MultiSourceConfig().to_dict(),
        "reading_error_sigmas_bpm": {
            "sitting_98pct_within_5bpm": round(SITTING_SIGMA, 3),
            "moving_91pct_within_5bpm": round(MOVING_SIGMA, 3),
        },
        "m1_steady_single_source": m1,
        "m2_changing_single_source": m2,
        "m3_mixed_watch5s_oura": m3,
        "m4_mixed_desk30s_oura": m4,
        "m5_delayed_cloud_sync": m5,
        "m6_transparency_audit": m6,
        "m7_runtime_and_rss": m7,
        "gates": gates,
    }
    out_path = _THIS_DIR / "results.json"
    out_path.write_text(json.dumps(results, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    return results


if __name__ == "__main__":
    res = main()
    print(
        json.dumps(
            {
                "gates": res["gates"],
                "m3a_inflation": res["m3_mixed_watch5s_oura"]["m3a_steady_watch5s_plus_oura300s"][
                    "error_inflation_vs_clean_watch"
                ],
                "m5_delayed_sync": res["m5_delayed_cloud_sync"],
                "m7_runtime_and_rss": res["m7_runtime_and_rss"],
            },
            indent=2,
        )
    )
