"""Seeded prospective synthetic evaluation for experiments/support/steady_gate.py.

Scores the four locked policies from docs/wearables.md across steady 5 s workout segments,
post-activity seated recoveries, sudden HR ramps/steps, 30 s desk-mode streams, unknown
look-back durations (5 s to 60 s), Apple's published reading errors, adversarial limits,
transparency/fault-injection checks, and 12-hour session runtime. Pure Python 3.9+ stdlib.
"""
from __future__ import annotations

import collections
import json
import math
import pathlib
import random
import statistics
import time

import steady_gate as sg
import support as s

SITTING_SIGMA, MOVING_SIGMA = (
    5.0 / statistics.NormalDist().inv_cdf((1.0 + share) / 2.0) for share in (0.98, 0.91)
)
LOOKBACK_SUPPORTS = tuple(
    s.Support(f"{d} s before", d, 0) for d in (5, 8, 15, 20, 30, 45, 60)
)
RECOVERY_TAUS = (30, 60, 120)
RAMP_HISTORIES = {
    "ramp 0.1 BPM/s": s.ramp(70, 0.1, 60),
    "ramp 0.3 BPM/s": s.ramp(70, 0.3, 60),
    "ramp 1.0 BPM/s": s.ramp(70, 1.0, 60),
}
STEP_HISTORIES = {
    "step 5 BPM": s.stairs(70, [(0, 5)]),
    "step 10 BPM": s.stairs(70, [(0, 10)]),
    "step 20 BPM": s.stairs(70, [(0, 20)]),
}
RAMP_AND_STEP = {**RAMP_HISTORIES, **STEP_HISTORIES}
STEADY_PULSE = s.stairs(70, [])
OK_CLOCK = sg.ClockState(status="ok", uncertainty_s=0.05, age_s=10.0)


def _sample_times(start: float, stop: float, cadence: float, rng: random.Random | None, jitter: float) -> list[float]:
    times: list[float] = []
    t = start
    while t <= stop:
        jt = rng.uniform(-jitter, jitter) if (rng is not None and jitter > 0.0) else 0.0
        times.append(t + jt)
        t += cadence
    times.sort()
    return times


def _synth_samples(
    pulse: s.Pulse,
    support: s.Support,
    times: list[float],
    *,
    sigma: float = 0.0,
    rho: float = 0.0,
    rng: random.Random | None = None,
    source: str = "workout_relay",
) -> list[sg.WatchSample]:
    out: list[sg.WatchSample] = []
    prev_err = 0.0
    innov_scale = math.sqrt(max(0.0, 1.0 - rho * rho))
    for t in times:
        base = pulse.mean(t - support.back, t + support.ahead)
        if sigma > 0.0 and rng is not None:
            if rho > 0.0:
                prev_err = rho * prev_err + innov_scale * rng.gauss(0.0, sigma)
                err = prev_err
            else:
                err = rng.gauss(0.0, sigma)
        else:
            err = 0.0
        bpm = max(25.0, min(250.0, base + err))
        out.append(sg.WatchSample(t, bpm, source))
    return out


class _Bucket:
    def __init__(self) -> None:
        self.total = 0
        self.labelled = 0
        self.wrong_gt2 = 0
        self.wrong_gt5 = 0
        self.worst_abs_err = 0.0
        self.statuses: collections.Counter[str] = collections.Counter()

    def update(self, decisions: list[sg.GateDecision], pulse: s.Pulse) -> None:
        for d in decisions:
            self.total += 1
            self.statuses[d.status] += 1
            if d.status == sg.STATUS_STEADY and d.label_bpm is not None:
                self.labelled += 1
                true_bpm = pulse.mean(d.start_s, d.end_s)
                err = abs(d.label_bpm - true_bpm)
                if err > self.worst_abs_err:
                    self.worst_abs_err = err
                if err > 2.0 + 1e-9:
                    self.wrong_gt2 += 1
                if err > 5.0 + 1e-9:
                    self.wrong_gt5 += 1

    def merge(self, other: _Bucket) -> None:
        self.total += other.total
        self.labelled += other.labelled
        self.wrong_gt2 += other.wrong_gt2
        self.wrong_gt5 += other.wrong_gt5
        self.worst_abs_err = max(self.worst_abs_err, other.worst_abs_err)
        self.statuses.update(other.statuses)

    def summary(self) -> dict[str, object]:
        labelled_rate = (self.labelled / self.total) if self.total else 0.0
        wrong2_rate = (self.wrong_gt2 / self.labelled) if self.labelled else 0.0
        wrong5_rate = (self.wrong_gt5 / self.labelled) if self.labelled else 0.0
        return {
            "total_windows": self.total,
            "labelled_windows": self.labelled,
            "labelled_rate": round(labelled_rate, 6),
            "abstention_rate": round(1.0 - labelled_rate, 6),
            "wrong_gt2_count": self.wrong_gt2,
            "wrong_gt2_rate": round(wrong2_rate, 6),
            "wrong_gt5_count": self.wrong_gt5,
            "wrong_gt5_rate": round(wrong5_rate, 6),
            "worst_abs_err_bpm": round(self.worst_abs_err, 3),
            "status_counts": dict(sorted(self.statuses.items())),
        }


def eval_steady_workout() -> dict[str, object]:
    """S1: True steady 5 s workout segments (interior + isolated 5-minute block yield)."""
    out: dict[str, object] = {}
    for label, sigma in (("sitting_error", SITTING_SIGMA), ("moving_error", MOVING_SIGMA), ("noiseless", 0.0)):
        interior = {p: _Bucket() for p in sg.POLICIES}
        block_5min = {p: _Bucket() for p in sg.POLICIES}
        interior_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(20, 1201, 20)]
        block_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(20, 301)]

        for support in s.ALLOWED:
            seeds = 40 if sigma > 0.0 else 5
            for seed in range(seeds):
                rng = random.Random(f"s1/{label}/{support.name}/{seed}")
                offset = rng.uniform(0.0, 5.0)
                times = _sample_times(-90.0 + offset, 1300.0, 5.0, rng, 0.4)
                samples = _synth_samples(STEADY_PULSE, support, times, sigma=sigma, rng=rng)
                for policy in sg.POLICIES:
                    interior[policy].update(
                        sg.classify_windows(interior_windows, samples, policy=policy, clock=OK_CLOCK),
                        STEADY_PULSE,
                    )

                # Isolated 5-minute steady block [0, 300] to measure edge warm-up/tail cost.
                if seed < 10:
                    b_times = _sample_times(offset, 300.0, 5.0, rng, 0.4)
                    b_samples = _synth_samples(STEADY_PULSE, support, b_times, sigma=sigma, rng=rng)
                    for policy in sg.POLICIES:
                        block_5min[policy].update(
                            sg.classify_windows(block_windows, b_samples, policy=policy, clock=OK_CLOCK),
                            STEADY_PULSE,
                        )

        out[label] = {
            "sigma_bpm": round(sigma, 3),
            "interior": {p: interior[p].summary() for p in sg.POLICIES},
            "isolated_5min_block": {p: block_5min[p].summary() for p in sg.POLICIES},
        }
    return out


def eval_recoveries() -> dict[str, object]:
    """S2: Post-activity seated recoveries (tau=30, 60, 120 s) over first two minutes."""
    windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(20, 121)]
    out: dict[str, object] = {}
    for label, sigma, seeds in (("sitting_error", SITTING_SIGMA, 30), ("noiseless", 0.0, 10)):
        pooled = {p: _Bucket() for p in sg.POLICIES}
        by_tau: dict[str, dict[str, dict[str, object]]] = {}
        for tau in RECOVERY_TAUS:
            pulse = s.recovery(70, 40, tau)
            tau_buckets = {p: _Bucket() for p in sg.POLICIES}
            for support in s.ALLOWED:
                for seed in range(seeds):
                    rng = random.Random(f"s2/{label}/{tau}/{support.name}/{seed}")
                    offset = (seed * 0.5) if sigma == 0.0 else rng.uniform(0.0, 5.0)
                    times = _sample_times(-90.0 + offset, 220.0, 5.0, rng if sigma > 0.0 else None, 0.25)
                    samples = _synth_samples(pulse, support, times, sigma=sigma, rng=rng if sigma > 0.0 else None)
                    for policy in sg.POLICIES:
                        decs = sg.classify_windows(windows, samples, policy=policy, clock=OK_CLOCK)
                        tau_buckets[policy].update(decs, pulse)
                        pooled[policy].update(decs, pulse)
            by_tau[f"tau_{tau}s"] = {p: tau_buckets[p].summary() for p in sg.POLICIES}
        out[label] = {
            "pooled": {p: pooled[p].summary() for p in sg.POLICIES},
            "by_tau": by_tau,
        }
    return out


def eval_ramps_and_steps() -> dict[str, object]:
    """S3: Sudden HR ramps (0.1, 0.3, 1.0 BPM/s) and steps (5, 10, 20 BPM)."""
    windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(0, 121)]
    out: dict[str, object] = {}
    for label, sigma, seeds in (("sitting_error", SITTING_SIGMA, 20), ("noiseless", 0.0, 10)):
        pooled = {p: _Bucket() for p in sg.POLICIES}
        ramps_only = {p: _Bucket() for p in sg.POLICIES}
        steps_only = {p: _Bucket() for p in sg.POLICIES}
        by_history: dict[str, dict[str, dict[str, object]]] = {}
        for name, pulse in RAMP_AND_STEP.items():
            h_buckets = {p: _Bucket() for p in sg.POLICIES}
            is_ramp = name in RAMP_HISTORIES
            for support in s.ALLOWED:
                for seed in range(seeds):
                    rng = random.Random(f"s3/{label}/{name}/{support.name}/{seed}")
                    offset = (seed * 0.5) if sigma == 0.0 else rng.uniform(0.0, 5.0)
                    times = _sample_times(-90.0 + offset, 220.0, 5.0, rng if sigma > 0.0 else None, 0.25)
                    samples = _synth_samples(pulse, support, times, sigma=sigma, rng=rng if sigma > 0.0 else None)
                    for policy in sg.POLICIES:
                        decs = sg.classify_windows(windows, samples, policy=policy, clock=OK_CLOCK)
                        h_buckets[policy].update(decs, pulse)
                        pooled[policy].update(decs, pulse)
                        (ramps_only if is_ramp else steps_only)[policy].update(decs, pulse)
            by_history[name] = {p: h_buckets[p].summary() for p in sg.POLICIES}
        out[label] = {
            "pooled": {p: pooled[p].summary() for p in sg.POLICIES},
            "ramps_only": {p: ramps_only[p].summary() for p in sg.POLICIES},
            "steps_only": {p: steps_only[p].summary() for p in sg.POLICIES},
            "by_history": by_history,
        }
    return out


def eval_desk_mode_30s() -> dict[str, object]:
    """S4: 30 s desk-mode streams with valid source/clock so cadence alone must abstain."""
    steady_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(20, 1201, 20)]
    rec_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(20, 121)]
    rec_pulse = s.recovery(70, 40, 60)

    steady_b = {p: _Bucket() for p in sg.POLICIES}
    rec_b = {p: _Bucket() for p in sg.POLICIES}
    pooled_b = {p: _Bucket() for p in sg.POLICIES}

    for seed in range(120):
        rng = random.Random(f"s4/steady/{seed}")
        offset = rng.uniform(0.0, 30.0)
        times = _sample_times(-90.0 + offset, 1320.0, 30.0, rng, 0.5)
        samples = _synth_samples(STEADY_PULSE, s.ALLOWED[0], times, sigma=SITTING_SIGMA, rng=rng)
        for policy in sg.POLICIES:
            decs = sg.classify_windows(steady_windows, samples, policy=policy, clock=OK_CLOCK)
            steady_b[policy].update(decs, STEADY_PULSE)
            pooled_b[policy].update(decs, STEADY_PULSE)

    for seed in range(80):
        rng = random.Random(f"s4/recovery/{seed}")
        offset = rng.uniform(0.0, 30.0)
        times = _sample_times(-90.0 + offset, 240.0, 30.0, rng, 0.5)
        samples = _synth_samples(rec_pulse, s.ALLOWED[3], times, sigma=SITTING_SIGMA, rng=rng)
        for policy in sg.POLICIES:
            decs = sg.classify_windows(rec_windows, samples, policy=policy, clock=OK_CLOCK)
            rec_b[policy].update(decs, rec_pulse)
            pooled_b[policy].update(decs, rec_pulse)

    return {
        "pooled": {p: pooled_b[p].summary() for p in sg.POLICIES},
        "steady_30s": {p: steady_b[p].summary() for p in sg.POLICIES},
        "recovery_30s": {p: rec_b[p].summary() for p in sg.POLICIES},
    }


def eval_lookback_sensitivity() -> dict[str, object]:
    """S5: Sensitivity to unknown look-back durations from 5 s to 60 s."""
    rec_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(20, 121)]
    ramp_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(0, 121)]
    histories = [
        ("recovery 30 s", s.recovery(70, 40, 30), rec_windows),
        ("recovery 60 s", s.recovery(70, 40, 60), rec_windows),
        ("recovery 120 s", s.recovery(70, 40, 120), rec_windows),
        ("ramp 0.3 BPM/s", RAMP_HISTORIES["ramp 0.3 BPM/s"], ramp_windows),
        ("ramp 1.0 BPM/s", RAMP_HISTORIES["ramp 1.0 BPM/s"], ramp_windows),
        ("step 20 BPM", STEP_HISTORIES["step 20 BPM"], ramp_windows),
    ]
    out: dict[str, object] = {}
    for label, sigma, seeds in (("sitting_error", SITTING_SIGMA, 15), ("noiseless", 0.0, 5)):
        by_lb: dict[str, dict[str, dict[str, object]]] = {}
        for support in LOOKBACK_SUPPORTS:
            buckets = {p: _Bucket() for p in sg.POLICIES}
            for hname, pulse, windows in histories:
                for seed in range(seeds):
                    rng = random.Random(f"s5/{label}/{support.name}/{hname}/{seed}")
                    offset = (seed * 1.0) if sigma == 0.0 else rng.uniform(0.0, 5.0)
                    times = _sample_times(-120.0 + offset, 260.0, 5.0, rng if sigma > 0.0 else None, 0.25)
                    samples = _synth_samples(pulse, support, times, sigma=sigma, rng=rng if sigma > 0.0 else None)
                    for policy in sg.POLICIES:
                        buckets[policy].update(
                            sg.classify_windows(windows, samples, policy=policy, clock=OK_CLOCK),
                            pulse,
                        )
            by_lb[support.name] = {p: buckets[p].summary() for p in sg.POLICIES}
        out[label] = by_lb

    # Added post-lock stress check: pure delayed 5 s windows (e.g., Bent 2020 40-60 s lag)
    # where readings stay flat past the 35 s post-bracket before moving.
    pure_delay: dict[str, dict[str, dict[str, object]]] = {}
    for lag_s in (40, 60):
        sup = s.Support(f"5 s, dated {lag_s} s late", lag_s + 5, -lag_s)
        buckets = {p: _Bucket() for p in sg.POLICIES}
        for hname, pulse, windows in histories:
            for offset in range(5):
                times = _sample_times(-120.0 + offset, 260.0, 5.0, None, 0.0)
                samples = _synth_samples(pulse, sup, times, sigma=0.0)
                for policy in sg.POLICIES:
                    buckets[policy].update(
                        sg.classify_windows(windows, samples, policy=policy, clock=OK_CLOCK),
                        pulse,
                    )
        pure_delay[sup.name] = {p: buckets[p].summary() for p in sg.POLICIES}
    out["pure_delay_stress_noiseless"] = pure_delay
    return out


def eval_error_and_adversarial() -> dict[str, object]:
    """S6: Reading error stress (AR(1) persistent error) and non-monotonic adversarial cases."""
    steady_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(20, 1201, 20)]
    ar1_buckets = {p: _Bucket() for p in sg.POLICIES}
    for seed in range(100):
        rng = random.Random(f"s6/ar1/{seed}")
        times = _sample_times(-90.0 + rng.uniform(0.0, 5.0), 1300.0, 5.0, rng, 0.3)
        samples = _synth_samples(STEADY_PULSE, s.ALLOWED[0], times, sigma=SITTING_SIGMA, rho=0.7, rng=rng)
        for policy in sg.POLICIES:
            ar1_buckets[policy].update(
                sg.classify_windows(steady_windows, samples, policy=policy, clock=OK_CLOCK),
                STEADY_PULSE,
            )

    adv_windows = [sg.WindowSpec(e - 20.0, float(e)) for e in range(-20, 81)]
    adv_cases = [
        ("breathing_5s_instant", s.breathing(70, 5, 5), s.ALLOWED[0], 1.25),
        ("breathing_5s_5s_avg", s.breathing(70, 5, 5), s.ALLOWED[1], 1.25),
        ("burst_4s_instant", s.stairs(70, [(0, 20), (4, -20)]), s.ALLOWED[0], 4.5),
        ("burst_10s_20s_avg", s.stairs(70, [(0, 20), (10, -20)]), s.ALLOWED[3], 0.0),
    ]
    adversarial: dict[str, dict[str, dict[str, object]]] = {}
    for cname, pulse, support, offset in adv_cases:
        buckets = {p: _Bucket() for p in sg.POLICIES}
        times = _sample_times(-100.0 + offset, 200.0, 5.0, None, 0.0)
        samples = _synth_samples(pulse, support, times, sigma=0.0)
        for policy in sg.POLICIES:
            buckets[policy].update(
                sg.classify_windows(adv_windows, samples, policy=policy, clock=OK_CLOCK),
                pulse,
            )
        adversarial[cname] = {p: buckets[p].summary() for p in sg.POLICIES}

    return {
        "persistent_ar1_rho07_steady": {p: ar1_buckets[p].summary() for p in sg.POLICIES},
        "adversarial_noiseless": adversarial,
    }


def eval_transparency_audit() -> dict[str, object]:
    """S7: Provenance, clock staleness, zero silent drops/relabeling, causal immutability."""
    trace = {
        "schema_version": 1,
        "decoder": "Pulse v0.4",
        "purpose": "local only",
        "camera_category": "Mac webcam",
        "max_lag_s": 1.6,
        "windows": [
            {
                "start_s": float(i),
                "end_s": float(i + 20),
                "status": "withheld" if i % 5 == 0 else "accepted",
                "reasons": ["weak_peak"] if i % 5 == 0 else [],
                "quality": 0.2 if i % 5 == 0 else 0.85,
                "camera_bpm": None if i % 5 == 0 else 70.5,
                "watch": (
                    {
                        "bpm": 72.0,
                        "source": "relay",
                        "observed_s": float(i + 19.0),
                        "end_minus_observed_s": 1.0,
                        "age_at_receipt_s": 0.5,
                        "provisional": True,
                        "uncertainty": "unknown Watch clock offset and measurement interval",
                    }
                    if i % 3 == 0
                    else None
                ),
            }
            for i in range(40)
        ],
    }
    samples = [sg.WatchSample(float(t), 70.0, "workout_relay") for t in range(-60, 140, 5)]
    checks: dict[str, dict[str, bool]] = {}

    for policy in (sg.POLICY_STEADY_WORKOUT, sg.POLICY_CONSERVATIVE_BRACKET):
        # 1. Default fail-closed on unverified source.
        unver = sg.annotate_comparison_trace(trace, samples, policy=policy)
        unver_ok = all(
            r["watch_steady_gate"]["status"] == sg.STATUS_UNVERIFIED_SOURCE
            for r in unver["windows"]
        )
        # 2. Stale clock check.
        stale = sg.annotate_comparison_trace(
            trace,
            samples,
            policy=policy,
            source="workout_relay",
            clock=sg.ClockState(status="ok", uncertainty_s=0.1, age_s=600.0),
        )
        stale_ok = all(
            r["watch_steady_gate"]["status"] == sg.STATUS_STALE_CLOCK
            for r in stale["windows"]
        )
        # 3. Verified workout + fresh clock: zero drops, zero silent relabeling.
        annotated = sg.annotate_comparison_trace(
            trace,
            samples,
            policy=policy,
            source="workout_relay",
            clock=OK_CLOCK,
        )
        no_drops = len(annotated["windows"]) == len(trace["windows"])
        no_relabel = all(
            a["status"] == b["status"]
            and a["camera_bpm"] == b["camera_bpm"]
            and a["watch"] == b["watch"]
            and a["watch_steady_gate"]["provisional"] is True
            for a, b in zip(annotated["windows"], trace["windows"])
        )
        # 4. Causal immutability once trailing horizon arrives.
        pulse = s.recovery(70, 40, 60)
        full_samples = _synth_samples(pulse, s.ALLOWED[3], [float(t) for t in range(-80, 220, 5)])
        win_specs = [sg.WindowSpec(float(e - 20), float(e)) for e in range(0, 120, 5)]
        final_decs = sg.classify_windows(win_specs, full_samples, policy=policy, clock=OK_CLOCK)
        settled: dict[int, sg.GateDecision] = {}
        causal_ok = True
        for prefix_len in range(5, len(full_samples) + 1):
            partial = sg.classify_windows(win_specs, full_samples[:prefix_len], policy=policy, clock=OK_CLOCK)
            for idx, dec in enumerate(partial):
                if dec.status != sg.STATUS_INSUFFICIENT_CONTEXT:
                    if idx in settled and settled[idx] != dec:
                        causal_ok = False
                    settled.setdefault(idx, dec)
        causal_ok = causal_ok and all(settled.get(i) == final_decs[i] for i in range(len(win_specs)))
        checks[policy] = {
            "unverified_source_withheld": unver_ok,
            "stale_clock_withheld": stale_ok,
            "zero_silent_row_drops": no_drops,
            "zero_silent_relabeling": no_relabel,
            "causal_immutability": causal_ok,
            "all_pass": all((unver_ok, stale_ok, no_drops, no_relabel, causal_ok)),
        }
    return checks


def eval_runtime_12h() -> dict[str, object]:
    """S8: Exact single-core runtime per 12-hour session (43,200 1 Hz + 2,160 20 s windows)."""
    rng = random.Random("s8/runtime_12h")
    # 12 hours = 43,200 s; 8,668 5 s readings covering [-60, 43280].
    samples = [
        sg.WatchSample(float(t), 70.0 + rng.gauss(0.0, SITTING_SIGMA), "workout_relay")
        for t in range(-60, 43281, 5)
    ]
    windows_1hz = [sg.WindowSpec(float(e - 20), float(e)) for e in range(20, 43220)]
    windows_20s = [sg.WindowSpec(float(e - 20), float(e)) for e in range(20, 43220, 20)]

    timings: dict[str, object] = {
        "session_hours": 12,
        "watch_readings": len(samples),
        "windows_1hz": len(windows_1hz),
        "windows_20s": len(windows_20s),
        "by_policy": {},
    }
    by_policy: dict[str, object] = {}
    for policy in sg.POLICIES:
        runs_1hz: list[float] = []
        for _ in range(3):
            t0 = time.perf_counter()
            decs = sg.classify_windows(windows_1hz, samples, policy=policy, clock=OK_CLOCK)
            runs_1hz.append(time.perf_counter() - t0)
        assert len(decs) == len(windows_1hz)

        t0 = time.perf_counter()
        decs_20s = sg.classify_windows(windows_20s, samples, policy=policy, clock=OK_CLOCK)
        t_20s = time.perf_counter() - t0
        assert len(decs_20s) == len(windows_20s)

        med_1hz = statistics.median(runs_1hz)
        by_policy[policy] = {
            "seconds_1hz_median": round(med_1hz, 4),
            "seconds_1hz_runs": [round(x, 4) for x in runs_1hz],
            "us_per_window_1hz": round(med_1hz * 1e6 / len(windows_1hz), 2),
            "seconds_20s_grid": round(t_20s, 4),
            "passes_10s_gate": med_1hz < 10.0,
        }
    timings["by_policy"] = by_policy
    return timings


def main() -> dict[str, object]:
    s1 = eval_steady_workout()
    s2 = eval_recoveries()
    s3 = eval_ramps_and_steps()
    s4 = eval_desk_mode_30s()
    s5 = eval_lookback_sensitivity()
    s6 = eval_error_and_adversarial()
    s7 = eval_transparency_audit()
    s8 = eval_runtime_12h()

    # Compute pooled S2-S4 metrics and exact Gate A-E verdicts per policy.
    pooled_s2_s4: dict[str, dict[str, object]] = {}
    gates: dict[str, dict[str, object]] = {}
    for policy in sg.POLICIES:
        r2 = s2["sitting_error"]["pooled"][policy]
        r3 = s3["sitting_error"]["pooled"][policy]
        r4 = s4["pooled"][policy]
        r1 = s1["sitting_error"]["interior"][policy]

        tot_lab = r2["labelled_windows"] + r3["labelled_windows"] + r4["labelled_windows"]
        tot_w2 = r2["wrong_gt2_count"] + r3["wrong_gt2_count"] + r4["wrong_gt2_count"]
        tot_w5 = r2["wrong_gt5_count"] + r3["wrong_gt5_count"] + r4["wrong_gt5_count"]
        pool_w2_rate = (tot_w2 / tot_lab) if tot_lab else 0.0
        pool_w5_rate = (tot_w5 / tot_lab) if tot_lab else 0.0
        pooled_s2_s4[policy] = {
            "labelled_windows": tot_lab,
            "wrong_gt2_count": tot_w2,
            "wrong_gt2_rate": round(pool_w2_rate, 6),
            "wrong_gt5_count": tot_w5,
            "wrong_gt5_rate": round(pool_w5_rate, 6),
            "worst_abs_err_bpm": round(
                max(r2["worst_abs_err_bpm"], r3["worst_abs_err_bpm"], r4["worst_abs_err_bpm"]), 3
            ),
        }

        gate_a = (
            r2["wrong_gt2_rate"] <= 0.02
            and r3["wrong_gt2_rate"] <= 0.02
            and r4["wrong_gt2_rate"] <= 0.02
            and pool_w2_rate <= 0.02
        )
        gate_b = r1["labelled_rate"] >= 0.85 and r1["wrong_gt2_rate"] <= 0.02
        gate_c = r4["abstention_rate"] >= 0.99
        gate_d = bool(s7.get(policy, {}).get("all_pass", False))
        gate_e = bool(s8["by_policy"][policy]["passes_10s_gate"])
        gates[policy] = {
            "gate_a_safety_le_2pct": gate_a,
            "gate_b_steady_yield_ge_85pct": gate_b,
            "gate_c_desk_abstention_ge_99pct": gate_c,
            "gate_d_transparency_audit": gate_d,
            "gate_e_runtime_lt_10s": gate_e,
            "all_gates_pass": all((gate_a, gate_b, gate_c, gate_d, gate_e)),
        }

    results = {
        "config": sg.GateConfig().to_dict(),
        "reading_error_sigmas_bpm": {
            "sitting_98pct_within_5bpm": round(SITTING_SIGMA, 3),
            "moving_91pct_within_5bpm": round(MOVING_SIGMA, 3),
        },
        "s1_steady_workout": s1,
        "s2_seated_recoveries": s2,
        "s3_ramps_and_steps": s3,
        "s4_desk_mode_30s": s4,
        "pooled_s2_to_s4_sitting_error": pooled_s2_s4,
        "s5_lookback_sensitivity": s5,
        "s6_error_and_adversarial": s6,
        "s7_transparency_audit": s7,
        "s8_runtime_12h": s8,
        "gates": gates,
    }
    out_path = pathlib.Path(__file__).with_name("steady_gate_results.json")
    out_path.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    return results


if __name__ == "__main__":
    res = main()
    print(json.dumps({"gates": res["gates"], "pooled_s2_to_s4": res["pooled_s2_to_s4_sitting_error"], "runtime_12h": res["s8_runtime_12h"]["by_policy"]}, indent=2))
