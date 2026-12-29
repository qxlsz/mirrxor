"""Pure-stdlib steady-state Apple Watch interval-support classifier and pairing gate.

Designed for offline annotation of mac_app comparison traces (schema_version=1, 5ba3b0e)
following Item 381 (05e79bd). Every input window receives one explicit non-silent
decision; existing trace rows and live point-match fields are never dropped or mutated.
All accepted labels remain provisional until a consented chest-strap session bounds the
Watch's unpublished averaging look-back interval.
"""
from __future__ import annotations

import bisect
import collections
import copy
import dataclasses
import math
from typing import Iterable, Mapping, Sequence, Union

WINDOW = 20.0
TOLERANCE = 2.0
MAX_LAG = 1.6
RAW_MAX_GAP = 35.0
BACK = 20.0
AHEAD = 5.0

STATUS_STEADY = "steady_provisional"
STATUS_UNVERIFIED_SOURCE = "withheld_unverified_source"
STATUS_STALE_CLOCK = "withheld_stale_clock"
STATUS_INSUFFICIENT_CONTEXT = "withheld_insufficient_context"
STATUS_SPARSE_CADENCE = "withheld_sparse_cadence"
STATUS_TRANSIENT_HR = "withheld_transient_hr"

ALL_STATUSES = (
    STATUS_STEADY,
    STATUS_UNVERIFIED_SOURCE,
    STATUS_STALE_CLOCK,
    STATUS_INSUFFICIENT_CONTEXT,
    STATUS_SPARSE_CADENCE,
    STATUS_TRANSIENT_HR,
)

POLICY_NAIVE = "naive_point_match"
POLICY_RAW_INTERVAL = "raw_interval_support"
POLICY_STEADY_WORKOUT = "steady_workout_interval"
POLICY_CONSERVATIVE_BRACKET = "conservative_bracket_gate"

POLICIES = (
    POLICY_NAIVE,
    POLICY_RAW_INTERVAL,
    POLICY_STEADY_WORKOUT,
    POLICY_CONSERVATIVE_BRACKET,
)

VERIFIED_WORKOUT_SOURCES = ("workout_relay", "workout_csv")

UNCERTAINTY_STEADY = (
    "provisional offline steady-state estimate; unpublished Watch look-back interval "
    "uncalibrated against chest strap"
)
UNCERTAINTY_NAIVE = (
    "provisional live point match; unknown Watch clock offset, cadence, and look-back interval"
)
UNCERTAINTY_RAW_INTERVAL = (
    "provisional raw interval support; unpublished Watch look-back interval, "
    "no workout-cadence or clock-freshness gate"
)
UNCERTAINTY_WITHHELD = (
    "withheld by offline steady-state gate; not used for comparison label"
)
CALIBRATION_NOTE = (
    "Offline steady-state gate only; Watch look-back interval remains uncalibrated "
    "without a consented chest-strap session."
)


@dataclasses.dataclass(frozen=True)
class WatchSample:
    """Single dated Watch BPM reading on the session time axis (seconds)."""

    timestamp_s: float
    bpm: float
    source: str = "workout_relay"


@dataclasses.dataclass(frozen=True)
class ClockState:
    """Clock-alignment provenance for a stream or window."""

    status: str = "ok"
    uncertainty_s: float = 0.0
    age_s: float = 0.0


@dataclasses.dataclass(frozen=True)
class WindowSpec:
    """Camera window bounds on the session time axis (seconds)."""

    start_s: float
    end_s: float


@dataclasses.dataclass(frozen=True)
class GateConfig:
    """Locked parameters for the four competing steady-state pairing policies."""

    window_s: float = WINDOW
    tolerance_bpm: float = TOLERANCE
    max_lag_s: float = MAX_LAG
    raw_max_gap_s: float = RAW_MAX_GAP
    back_s: float = BACK
    ahead_s: float = AHEAD
    verified_workout_sources: tuple[str, ...] = VERIFIED_WORKOUT_SOURCES
    max_clock_uncertainty_s: float = 1.0
    max_clock_age_s: float = 300.0
    workout_max_gap_s: float = 12.0
    workout_median_gap_s: float = 7.5
    workout_min_samples: int = 6
    workout_half_range_bpm: float = 1.65
    workout_max_slope_bpm_s: float = 0.11
    workout_max_spread_bpm: float = 3.5
    bracket_pre_s: float = 25.0
    bracket_post_s: float = 35.0
    bracket_min_samples: int = 12
    bracket_min_pre_samples: int = 3
    bracket_min_core_samples: int = 3
    bracket_min_post_samples: int = 5
    bracket_half_range_bpm: float = 1.75
    bracket_max_slope_bpm_s: float = 0.055
    bracket_max_pre_post_diff_bpm: float = 2.8
    bracket_max_pre_core_diff_bpm: float = 3.2
    bracket_max_post_core_diff_bpm: float = 3.0
    bracket_max_spread_bpm: float = 3.3

    def to_dict(self) -> dict[str, object]:
        data = dataclasses.asdict(self)
        data["verified_workout_sources"] = list(self.verified_workout_sources)
        return data


@dataclasses.dataclass(frozen=True)
class GateDecision:
    """Explicit non-silent per-window Watch pairing decision."""

    start_s: float
    end_s: float
    policy: str
    status: str
    reasons: tuple[str, ...]
    label_bpm: float | None
    interval_low_bpm: float | None
    interval_high_bpm: float | None
    provisional: bool
    uncertainty: str
    sample_count: int
    max_gap_s: float | None
    median_gap_s: float | None
    slope_bpm_s: float | None
    spread_bpm: float | None
    source: str
    clock_status: str

    def to_dict(self) -> dict[str, object]:
        return {
            "start_s": _round_opt(self.start_s),
            "end_s": _round_opt(self.end_s),
            "policy": self.policy,
            "status": self.status,
            "reasons": list(self.reasons),
            "label_bpm": _round_opt(self.label_bpm),
            "interval_low_bpm": _round_opt(self.interval_low_bpm),
            "interval_high_bpm": _round_opt(self.interval_high_bpm),
            "provisional": self.provisional,
            "uncertainty": self.uncertainty,
            "sample_count": self.sample_count,
            "max_gap_s": _round_opt(self.max_gap_s),
            "median_gap_s": _round_opt(self.median_gap_s),
            "slope_bpm_s": _round_opt(self.slope_bpm_s),
            "spread_bpm": _round_opt(self.spread_bpm),
            "source": self.source,
            "clock_status": self.clock_status,
        }


def _round_opt(value: float | None, digits: int = 6) -> float | None:
    if value is None:
        return None
    if not math.isfinite(value):
        raise ValueError(f"Non-finite gate value: {value!r}")
    return round(float(value), digits)


def _median_sorted(values: list[float]) -> float:
    n = len(values)
    mid = n // 2
    if n % 2:
        return values[mid]
    return 0.5 * (values[mid - 1] + values[mid])


class SampleIndex:
    """Indexed Watch readings supporting O(1) prefix stats and cached step-function areas."""

    def __init__(
        self,
        samples: Iterable[Union[WatchSample, tuple[float, float]]],
        default_source: str = "workout_relay",
    ) -> None:
        normalized: list[tuple[float, float, str]] = []
        self.invalid_samples = 0
        for item in samples:
            if isinstance(item, WatchSample):
                ts, bpm, src = item.timestamp_s, item.bpm, item.source
            else:
                ts, bpm = item
                src = default_source
            if (
                not isinstance(ts, (int, float))
                or not isinstance(bpm, (int, float))
                or not math.isfinite(ts)
                or not math.isfinite(bpm)
                or bpm <= 0.0
                or bpm > 300.0
            ):
                self.invalid_samples += 1
                continue
            normalized.append((float(ts), float(bpm), str(src)))

        normalized.sort(key=lambda x: x[0])

        dates: list[float] = []
        values: list[float] = []
        sources: list[str] = []
        conflict_times: list[float] = []

        i = 0
        n = len(normalized)
        while i < n:
            ts = normalized[i][0]
            j = i + 1
            while j < n and normalized[j][0] == ts:
                j += 1
            if j == i + 1:
                dates.append(ts)
                values.append(normalized[i][1])
                sources.append(normalized[i][2])
            else:
                bpms = {normalized[k][1] for k in range(i, j)}
                srcs = {normalized[k][2] for k in range(i, j)}
                if len(bpms) == 1 and len(srcs) == 1:
                    dates.append(ts)
                    values.append(normalized[i][1])
                    sources.append(normalized[i][2])
                else:
                    conflict_times.append(ts)
                    # Keep first value for indexing continuity, while recording conflict timestamp.
                    dates.append(ts)
                    values.append(normalized[i][1])
                    sources.append("conflict")
            i = j

        self.dates = dates
        self.values = values
        self.sources = sources
        self.conflict_times = conflict_times

        self.held = [0.0]
        self.following = [0.0]
        self._held_cache: dict[float, float] = {}
        self._following_cache: dict[float, float] = {}

        # Centered prefix sums prevent float cancellation on large Unix epoch timestamps.
        self._t0 = dates[0] if dates else 0.0
        self._y0 = values[0] if values else 0.0
        self._pref_t = [0.0]
        self._pref_t2 = [0.0]
        self._pref_y = [0.0]
        self._pref_y2 = [0.0]
        self._pref_ty = [0.0]

        for k, (d, v) in enumerate(zip(dates, values)):
            if k > 0:
                gap = d - dates[k - 1]
                self.held.append(self.held[-1] + gap * values[k - 1])
                self.following.append(self.following[-1] + gap * v)
            dt = d - self._t0
            dy = v - self._y0
            self._pref_t.append(self._pref_t[-1] + dt)
            self._pref_t2.append(self._pref_t2[-1] + dt * dt)
            self._pref_y.append(self._pref_y[-1] + dy)
            self._pref_y2.append(self._pref_y2[-1] + dy * dy)
            self._pref_ty.append(self._pref_ty[-1] + dt * dy)

    def __len__(self) -> int:
        return len(self.dates)

    def area_held(self, t: float) -> float:
        cached = self._held_cache.get(t)
        if cached is not None:
            return cached
        i = bisect.bisect_right(self.dates, t) - 1
        past = t - self.dates[i]
        val = self.held[i] + (past * self.values[i] if past else 0.0)
        self._held_cache[t] = val
        return val

    def area_following(self, t: float) -> float:
        cached = self._following_cache.get(t)
        if cached is not None:
            return cached
        i = bisect.bisect_right(self.dates, t) - 1
        past = t - self.dates[i]
        val = self.following[i] + (past * self.values[i + 1] if past else 0.0)
        self._following_cache[t] = val
        return val

    def slice_mean(self, lo: int, hi: int) -> float | None:
        count = hi - lo
        if count <= 0:
            return None
        return self._y0 + (self._pref_y[hi] - self._pref_y[lo]) / count

    def slice_slope_and_std(self, lo: int, hi: int) -> tuple[float | None, float | None]:
        count = hi - lo
        if count < 2:
            return None, None
        st = self._pref_t[hi] - self._pref_t[lo]
        st2 = self._pref_t2[hi] - self._pref_t2[lo]
        sy = self._pref_y[hi] - self._pref_y[lo]
        sy2 = self._pref_y2[hi] - self._pref_y2[lo]
        sty = self._pref_ty[hi] - self._pref_ty[lo]
        sxx = st2 - (st * st) / count
        syy = sy2 - (sy * sy) / count
        sxy = sty - (st * sy) / count
        slope = (sxy / sxx) if sxx > 1e-12 else 0.0
        var = max(0.0, syy) / (count - 1)
        return slope, math.sqrt(var)

    def gap_stats(self, first: int, last: int) -> tuple[float | None, float | None]:
        if last <= first:
            return None, None
        dates = self.dates
        gaps = [dates[k + 1] - dates[k] for k in range(first, last)]
        max_gap = max(gaps)
        gaps.sort()
        return max_gap, _median_sorted(gaps)

    def has_conflict_in(self, first: int, last: int) -> bool:
        if not self.conflict_times or first > last:
            return False
        t_lo = self.dates[first]
        t_hi = self.dates[last]
        idx = bisect.bisect_left(self.conflict_times, t_lo)
        return idx < len(self.conflict_times) and self.conflict_times[idx] <= t_hi

    def unverified_sources_in(
        self, first: int, last: int, allowed: tuple[str, ...]
    ) -> bool:
        allowed_set = set(allowed)
        for k in range(first, last + 1):
            if self.sources[k] not in allowed_set:
                return True
        return False

    def interval_bounds(
        self, start_s: float, end_s: float, back_s: float, ahead_s: float
    ) -> tuple[float, float]:
        """Exact Item 381 interval-support bounds over delays [-ahead_s, +back_s]."""
        width = end_s - start_s
        if width <= 0.0:
            raise ValueError("Window width must be positive")
        d_start = -int(round(ahead_s))
        d_end = int(round(back_s))
        area_held = self.area_held
        inv_w = 1.0 / width
        low = math.inf
        high = -math.inf
        for delay in range(d_start, d_end + 1):
            avg = (area_held(end_s + delay) - area_held(start_s + delay)) * inv_w
            if avg < low:
                low = avg
            if avg > high:
                high = avg
        # Include the following-reading upper/lower bound at the maximum look-back delay.
        late_avg = (
            self.area_following(end_s + back_s) - self.area_following(start_s + back_s)
        ) * inv_w
        if late_avg < low:
            low = late_avg
        if late_avg > high:
            high = late_avg
        return low, high


def _normalize_windows(
    windows: Sequence[Union[WindowSpec, tuple[float, float]]]
) -> list[WindowSpec]:
    out: list[WindowSpec] = []
    for w in windows:
        if isinstance(w, WindowSpec):
            out.append(w)
        else:
            out.append(WindowSpec(float(w[0]), float(w[1])))
    return out


def _check_clock(clock: ClockState | None, config: GateConfig) -> tuple[bool, tuple[str, ...], str]:
    if clock is None:
        return False, ("clock_missing",), "missing"
    reasons: list[str] = []
    if clock.status != "ok":
        reasons.append(f"clock_status_{clock.status or 'unknown'}")
    if (
        not isinstance(clock.uncertainty_s, (int, float))
        or not math.isfinite(clock.uncertainty_s)
        or clock.uncertainty_s < 0.0
        or clock.uncertainty_s > config.max_clock_uncertainty_s
    ):
        reasons.append("clock_uncertainty_exceeded")
    if (
        not isinstance(clock.age_s, (int, float))
        or not math.isfinite(clock.age_s)
        or clock.age_s < 0.0
        or clock.age_s > config.max_clock_age_s
    ):
        reasons.append("clock_age_exceeded")
    return not reasons, tuple(reasons), clock.status


def _resolve_clock_for_window(
    clock: Union[ClockState, Sequence[ClockState | None], None], idx: int
) -> ClockState | None:
    if clock is None or isinstance(clock, ClockState):
        return clock
    return clock[idx]


def _classify_naive(
    windows: list[WindowSpec],
    index: SampleIndex,
    source: str,
    clock: Union[ClockState, Sequence[ClockState | None], None],
    config: GateConfig,
) -> list[GateDecision]:
    """Mirror mac_app/session.py live rule: first reading ending within MAX_LAG."""
    ends = [w.end_s for w in windows]
    paired: dict[int, float] = {}
    for date, value in zip(index.dates, index.values):
        pos = bisect.bisect_right(ends, date)
        if pos < len(ends) and ends[pos] - date <= config.max_lag_s:
            if date >= windows[pos].start_s and pos not in paired:
                paired[pos] = value

    decisions: list[GateDecision] = []
    for idx, w in enumerate(windows):
        cstate = _resolve_clock_for_window(clock, idx)
        cstatus = cstate.status if cstate is not None else "missing"
        bpm = paired.get(idx)
        if bpm is not None:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_NAIVE,
                    status=STATUS_STEADY,
                    reasons=(),
                    label_bpm=bpm,
                    interval_low_bpm=bpm,
                    interval_high_bpm=bpm,
                    provisional=True,
                    uncertainty=UNCERTAINTY_NAIVE,
                    sample_count=1,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
        else:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_NAIVE,
                    status=STATUS_SPARSE_CADENCE,
                    reasons=("no_reading_within_max_lag",),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=0,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
    return decisions


def _classify_raw_interval(
    windows: list[WindowSpec],
    index: SampleIndex,
    source: str,
    clock: Union[ClockState, Sequence[ClockState | None], None],
    config: GateConfig,
) -> list[GateDecision]:
    """Mirror Item 381 support.interval (back=20, ahead=5, max_gap=35, tol=2.0)."""
    dates = index.dates
    n_dates = len(dates)
    decisions: list[GateDecision] = []

    for idx, w in enumerate(windows):
        cstate = _resolve_clock_for_window(clock, idx)
        cstatus = cstate.status if cstate is not None else "missing"
        span_lo = w.start_s - config.ahead_s
        span_hi = w.end_s + config.back_s
        first = bisect.bisect_right(dates, span_lo) - 1
        last = bisect.bisect_left(dates, span_hi)
        in_lo = bisect.bisect_left(dates, span_lo)
        in_hi = bisect.bisect_right(dates, span_hi)
        sample_count = max(0, in_hi - in_lo)

        if first < 0 or last >= n_dates:
            reasons = []
            if first < 0:
                reasons.append("waiting_pre_context")
            if last >= n_dates:
                reasons.append("waiting_post_context")
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_RAW_INTERVAL,
                    status=STATUS_INSUFFICIENT_CONTEXT,
                    reasons=tuple(reasons),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        max_gap, median_gap = index.gap_stats(first, last)
        if max_gap is None or max_gap > config.raw_max_gap_s:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_RAW_INTERVAL,
                    status=STATUS_SPARSE_CADENCE,
                    reasons=("raw_max_gap_exceeded",),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        low, high = index.interval_bounds(w.start_s, w.end_s, config.back_s, config.ahead_s)
        half_range = 0.5 * (high - low)
        if half_range > config.tolerance_bpm:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_RAW_INTERVAL,
                    status=STATUS_TRANSIENT_HR,
                    reasons=("interval_half_range_exceeded",),
                    label_bpm=None,
                    interval_low_bpm=low,
                    interval_high_bpm=high,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
        else:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_RAW_INTERVAL,
                    status=STATUS_STEADY,
                    reasons=(),
                    label_bpm=0.5 * (low + high),
                    interval_low_bpm=low,
                    interval_high_bpm=high,
                    provisional=True,
                    uncertainty=UNCERTAINTY_RAW_INTERVAL,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
    return decisions


def _classify_steady_workout(
    windows: list[WindowSpec],
    index: SampleIndex,
    source: str,
    clock: Union[ClockState, Sequence[ClockState | None], None],
    config: GateConfig,
) -> list[GateDecision]:
    """Steady-workout interval support with source, clock, cadence, slope, and spread gates."""
    dates = index.dates
    n_dates = len(dates)
    stream_source_ok = source in config.verified_workout_sources
    decisions: list[GateDecision] = []

    for idx, w in enumerate(windows):
        cstate = _resolve_clock_for_window(clock, idx)
        clock_ok, clock_reasons, cstatus = _check_clock(cstate, config)

        if not stream_source_ok:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_STEADY_WORKOUT,
                    status=STATUS_UNVERIFIED_SOURCE,
                    reasons=(f"unverified_source_{source or 'empty'}",),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=0,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        if not clock_ok:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_STEADY_WORKOUT,
                    status=STATUS_STALE_CLOCK,
                    reasons=clock_reasons,
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=0,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        span_lo = w.start_s - config.ahead_s
        span_hi = w.end_s + config.back_s
        first = bisect.bisect_right(dates, span_lo) - 1
        last = bisect.bisect_left(dates, span_hi)
        in_lo = bisect.bisect_left(dates, span_lo)
        in_hi = bisect.bisect_right(dates, span_hi)
        sample_count = max(0, in_hi - in_lo)

        if first < 0 or last >= n_dates:
            reasons = []
            if first < 0:
                reasons.append("waiting_pre_context")
            if last >= n_dates:
                reasons.append("waiting_post_context")
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_STEADY_WORKOUT,
                    status=STATUS_INSUFFICIENT_CONTEXT,
                    reasons=tuple(reasons),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        if index.has_conflict_in(first, last) or index.unverified_sources_in(
            first, last, config.verified_workout_sources
        ):
            src_reasons = []
            if index.has_conflict_in(first, last):
                src_reasons.append("conflicting_duplicate_timestamp")
            if index.unverified_sources_in(first, last, config.verified_workout_sources):
                src_reasons.append("unverified_sample_in_span")
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_STEADY_WORKOUT,
                    status=STATUS_UNVERIFIED_SOURCE,
                    reasons=tuple(src_reasons),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        max_gap, median_gap = index.gap_stats(first, last)
        cadence_reasons: list[str] = []
        if sample_count < config.workout_min_samples:
            cadence_reasons.append("too_few_samples")
        if max_gap is None or max_gap > config.workout_max_gap_s:
            cadence_reasons.append("max_gap_exceeded")
        if median_gap is None or median_gap > config.workout_median_gap_s:
            cadence_reasons.append("median_gap_exceeded")

        if cadence_reasons:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_STEADY_WORKOUT,
                    status=STATUS_SPARSE_CADENCE,
                    reasons=tuple(cadence_reasons),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        low, high = index.interval_bounds(w.start_s, w.end_s, config.back_s, config.ahead_s)
        half_range = 0.5 * (high - low)
        slope, spread = index.slice_slope_and_std(in_lo, in_hi)

        hr_reasons: list[str] = []
        if half_range > config.workout_half_range_bpm:
            hr_reasons.append("interval_half_range_exceeded")
        if slope is None or abs(slope) > config.workout_max_slope_bpm_s:
            hr_reasons.append("local_slope_exceeded")
        if spread is None or spread > config.workout_max_spread_bpm:
            hr_reasons.append("local_spread_exceeded")

        if hr_reasons:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_STEADY_WORKOUT,
                    status=STATUS_TRANSIENT_HR,
                    reasons=tuple(hr_reasons),
                    label_bpm=None,
                    interval_low_bpm=low,
                    interval_high_bpm=high,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=slope,
                    spread_bpm=spread,
                    source=source,
                    clock_status=cstatus,
                )
            )
        else:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_STEADY_WORKOUT,
                    status=STATUS_STEADY,
                    reasons=(),
                    label_bpm=0.5 * (low + high),
                    interval_low_bpm=low,
                    interval_high_bpm=high,
                    provisional=True,
                    uncertainty=UNCERTAINTY_STEADY,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=slope,
                    spread_bpm=spread,
                    source=source,
                    clock_status=cstatus,
                )
            )
    return decisions


def _classify_conservative_bracket(
    windows: list[WindowSpec],
    index: SampleIndex,
    source: str,
    clock: Union[ClockState, Sequence[ClockState | None], None],
    config: GateConfig,
) -> list[GateDecision]:
    """Conservative two-sided pre/post bracket steady gate with clamped bracket-mean label."""
    dates = index.dates
    n_dates = len(dates)
    stream_source_ok = source in config.verified_workout_sources
    decisions: list[GateDecision] = []

    for idx, w in enumerate(windows):
        cstate = _resolve_clock_for_window(clock, idx)
        clock_ok, clock_reasons, cstatus = _check_clock(cstate, config)

        if not stream_source_ok:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_CONSERVATIVE_BRACKET,
                    status=STATUS_UNVERIFIED_SOURCE,
                    reasons=(f"unverified_source_{source or 'empty'}",),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=0,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        if not clock_ok:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_CONSERVATIVE_BRACKET,
                    status=STATUS_STALE_CLOCK,
                    reasons=clock_reasons,
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=0,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        pre_lo_t = w.start_s - config.bracket_pre_s
        post_hi_t = w.end_s + config.bracket_post_s
        # Also guarantee the Item 381 interval span [-ahead, +back] is covered.
        cover_lo_t = min(pre_lo_t, w.start_s - config.ahead_s)
        cover_hi_t = max(post_hi_t, w.end_s + config.back_s)

        first = bisect.bisect_right(dates, cover_lo_t) - 1
        last = bisect.bisect_left(dates, cover_hi_t)
        in_lo = bisect.bisect_left(dates, pre_lo_t)
        in_hi = bisect.bisect_right(dates, post_hi_t)
        sample_count = max(0, in_hi - in_lo)

        if first < 0 or last >= n_dates:
            reasons = []
            if first < 0:
                reasons.append("waiting_pre_bracket")
            if last >= n_dates:
                reasons.append("waiting_post_bracket")
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_CONSERVATIVE_BRACKET,
                    status=STATUS_INSUFFICIENT_CONTEXT,
                    reasons=tuple(reasons),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        if index.has_conflict_in(first, last) or index.unverified_sources_in(
            first, last, config.verified_workout_sources
        ):
            src_reasons = []
            if index.has_conflict_in(first, last):
                src_reasons.append("conflicting_duplicate_timestamp")
            if index.unverified_sources_in(first, last, config.verified_workout_sources):
                src_reasons.append("unverified_sample_in_bracket")
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_CONSERVATIVE_BRACKET,
                    status=STATUS_UNVERIFIED_SOURCE,
                    reasons=tuple(src_reasons),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        # Partition bracket into three disjoint sub-spans:
        # pre: [start - pre_s, start), core: [start, end], post: (end, end + post_s]
        core_lo = bisect.bisect_left(dates, w.start_s)
        core_hi = bisect.bisect_right(dates, w.end_s)
        n_pre = max(0, core_lo - in_lo)
        n_core = max(0, core_hi - core_lo)
        n_post = max(0, in_hi - core_hi)

        max_gap, median_gap = index.gap_stats(first, last)
        cadence_reasons: list[str] = []
        if sample_count < config.bracket_min_samples:
            cadence_reasons.append("too_few_bracket_samples")
        if n_pre < config.bracket_min_pre_samples:
            cadence_reasons.append("too_few_pre_samples")
        if n_core < config.bracket_min_core_samples:
            cadence_reasons.append("too_few_core_samples")
        if n_post < config.bracket_min_post_samples:
            cadence_reasons.append("too_few_post_samples")
        if max_gap is None or max_gap > config.workout_max_gap_s:
            cadence_reasons.append("max_gap_exceeded")
        if median_gap is None or median_gap > config.workout_median_gap_s:
            cadence_reasons.append("median_gap_exceeded")

        if cadence_reasons:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_CONSERVATIVE_BRACKET,
                    status=STATUS_SPARSE_CADENCE,
                    reasons=tuple(cadence_reasons),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    source=source,
                    clock_status=cstatus,
                )
            )
            continue

        low, high = index.interval_bounds(w.start_s, w.end_s, config.back_s, config.ahead_s)
        half_range = 0.5 * (high - low)
        slope, spread = index.slice_slope_and_std(in_lo, in_hi)
        pre_mean = index.slice_mean(in_lo, core_lo)
        core_mean = index.slice_mean(core_lo, core_hi)
        post_mean = index.slice_mean(core_hi, in_hi)
        bracket_mean = index.slice_mean(in_lo, in_hi)

        hr_reasons: list[str] = []
        if half_range > config.bracket_half_range_bpm:
            hr_reasons.append("interval_half_range_exceeded")
        if slope is None or abs(slope) > config.bracket_max_slope_bpm_s:
            hr_reasons.append("bracket_slope_exceeded")
        if (
            pre_mean is None
            or post_mean is None
            or abs(pre_mean - post_mean) > config.bracket_max_pre_post_diff_bpm
        ):
            hr_reasons.append("pre_post_diff_exceeded")
        if (
            pre_mean is None
            or core_mean is None
            or abs(pre_mean - core_mean) > config.bracket_max_pre_core_diff_bpm
        ):
            hr_reasons.append("pre_core_diff_exceeded")
        if (
            post_mean is None
            or core_mean is None
            or abs(post_mean - core_mean) > config.bracket_max_post_core_diff_bpm
        ):
            hr_reasons.append("post_core_diff_exceeded")
        if spread is None or spread > config.bracket_max_spread_bpm:
            hr_reasons.append("bracket_spread_exceeded")

        if hr_reasons or bracket_mean is None:
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_CONSERVATIVE_BRACKET,
                    status=STATUS_TRANSIENT_HR,
                    reasons=tuple(hr_reasons),
                    label_bpm=None,
                    interval_low_bpm=low,
                    interval_high_bpm=high,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=slope,
                    spread_bpm=spread,
                    source=source,
                    clock_status=cstatus,
                )
            )
        else:
            # Clamp bracket mean into [low, high] to preserve exact Item 381 monotonic bounds.
            label = min(high, max(low, bracket_mean))
            decisions.append(
                GateDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_CONSERVATIVE_BRACKET,
                    status=STATUS_STEADY,
                    reasons=(),
                    label_bpm=label,
                    interval_low_bpm=low,
                    interval_high_bpm=high,
                    provisional=True,
                    uncertainty=UNCERTAINTY_STEADY,
                    sample_count=sample_count,
                    max_gap_s=max_gap,
                    median_gap_s=median_gap,
                    slope_bpm_s=slope,
                    spread_bpm=spread,
                    source=source,
                    clock_status=cstatus,
                )
            )
    return decisions


def classify_windows(
    windows: Sequence[Union[WindowSpec, tuple[float, float]]],
    samples: Iterable[Union[WatchSample, tuple[float, float]]],
    *,
    policy: str = POLICY_CONSERVATIVE_BRACKET,
    source: str = "workout_relay",
    clock: Union[ClockState, Sequence[ClockState | None], None] = ClockState(),
    config: GateConfig | None = None,
) -> list[GateDecision]:
    """Classify every camera window under the chosen policy with zero silent drops."""
    if policy not in POLICIES:
        raise ValueError(f"Unknown policy {policy!r}; expected one of {POLICIES}")
    cfg = config if config is not None else GateConfig()
    specs = _normalize_windows(windows)
    if not isinstance(clock, (ClockState, type(None))) and len(clock) != len(specs):
        raise ValueError("Per-window clock sequence must match len(windows)")
    index = SampleIndex(samples, default_source=source)

    if policy == POLICY_NAIVE:
        decisions = _classify_naive(specs, index, source, clock, cfg)
    elif policy == POLICY_RAW_INTERVAL:
        decisions = _classify_raw_interval(specs, index, source, clock, cfg)
    elif policy == POLICY_STEADY_WORKOUT:
        decisions = _classify_steady_workout(specs, index, source, clock, cfg)
    else:
        decisions = _classify_conservative_bracket(specs, index, source, clock, cfg)

    assert len(decisions) == len(specs)
    return decisions


def annotate_comparison_trace(
    trace: Mapping[str, object],
    samples: Iterable[Union[WatchSample, tuple[float, float]]],
    *,
    policy: str = POLICY_CONSERVATIVE_BRACKET,
    source: str = "unverified",
    clock: Union[ClockState, Sequence[ClockState | None], None] = None,
    origin_s: float = 0.0,
    config: GateConfig | None = None,
) -> dict[str, object]:
    """Attach offline steady-gate decisions to a mac_app schema_version=1 comparison trace.

    Contract guarantees:
    - Input trace is never mutated; returns a new JSON-serializable dict.
    - Zero silent row drops: output windows match input windows 1-to-1 in order.
    - Zero silent relabeling: existing `status`, `reasons`, `camera_bpm`, and live `watch`
      fields are left completely intact; offline output is attached under `watch_steady_gate`.
    - Defaults (`source="unverified"`, `clock=None`) fail closed with explicit withheld tags
      unless verified workout provenance and fresh bounded clock alignment are provided.
    """
    if trace.get("schema_version") != 1:
        raise ValueError(f"Unsupported trace schema_version: {trace.get('schema_version')!r}")
    in_windows = trace.get("windows")
    if not isinstance(in_windows, list):
        raise ValueError("Comparison trace must contain a 'windows' list")

    cfg = config if config is not None else GateConfig()
    shifted_samples: list[WatchSample] = []
    for item in samples:
        if isinstance(item, WatchSample):
            shifted_samples.append(
                WatchSample(item.timestamp_s - origin_s, item.bpm, item.source)
            )
        else:
            shifted_samples.append(WatchSample(float(item[0]) - origin_s, float(item[1]), source))

    specs = [WindowSpec(float(row["start_s"]), float(row["end_s"])) for row in in_windows]
    decisions = classify_windows(
        specs,
        shifted_samples,
        policy=policy,
        source=source,
        clock=clock,
        config=cfg,
    )

    out = copy.deepcopy(dict(trace))
    out_windows = out["windows"]
    assert isinstance(out_windows, list) and len(out_windows) == len(in_windows)

    counts: collections.Counter[str] = collections.Counter()
    for row, decision in zip(out_windows, decisions):
        counts[decision.status] += 1
        gate_payload = decision.to_dict()
        cam_bpm = row.get("camera_bpm")
        live_watch = row.get("watch")
        live_bpm = live_watch.get("bpm") if isinstance(live_watch, Mapping) else None
        gate_payload["camera_minus_steady_bpm"] = (
            _round_opt(cam_bpm - decision.label_bpm)
            if cam_bpm is not None and decision.label_bpm is not None
            else None
        )
        gate_payload["live_watch_minus_steady_bpm"] = (
            _round_opt(live_bpm - decision.label_bpm)
            if live_bpm is not None and decision.label_bpm is not None
            else None
        )
        row["watch_steady_gate"] = gate_payload

    out["watch_steady_gate_meta"] = {
        "policy": policy,
        "provisional": True,
        "total_windows": len(out_windows),
        "status_counts": {status: counts[status] for status in ALL_STATUSES if counts[status]},
        "config": cfg.to_dict(),
        "calibration_note": CALIBRATION_NOTE,
    }
    return out
