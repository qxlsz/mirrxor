"""Pure-stdlib multi-source wearable cadence, deduplication, and delayed session correlator.

Evaluates Apple Watch (5 s workout vs 30 s desk), Oura Ring (60 s workout/live vs ~300 s
daytime), and mixed Apple Health / Google Health Connect exports for mirrxor.com delayed
[session_start, session_end] correlation.

Builds directly on the locked conservative_bracket_gate in experiments/support/steady_gate.py
without modifying steady_gate.py or live Mac/Watch apps. Pure Python 3.9+ stdlib only.
"""
from __future__ import annotations

import bisect
import collections
import copy
import dataclasses
import math
import pathlib
import sys
from typing import Iterable, Mapping, Sequence, Union

_SUPPORT_DIR = str(pathlib.Path(__file__).resolve().parent.parent)
if _SUPPORT_DIR not in sys.path:
    sys.path.insert(0, _SUPPORT_DIR)

import steady_gate as sg

# Non-silent status tags for mirrxor.com delayed [session_start, session_end] correlation.
STATUS_STEADY_WINDOW = "steady_window_provisional"
STATUS_COARSE_SESSION = "coarse_session_mean_only"
STATUS_PENDING_SYNC = "withheld_pending_sync"
STATUS_MIXED_SOURCES = "withheld_mixed_sources"
STATUS_UNVERIFIED_SOURCE = "withheld_unverified_source"
STATUS_STALE_CLOCK = "withheld_stale_clock"
STATUS_SPARSE_CADENCE = "withheld_sparse_cadence"
STATUS_TRANSIENT_HR = "withheld_transient_hr"
STATUS_INSUFFICIENT_CONTEXT = "withheld_insufficient_context"

ALL_STATUSES = (
    STATUS_STEADY_WINDOW,
    STATUS_COARSE_SESSION,
    STATUS_PENDING_SYNC,
    STATUS_MIXED_SOURCES,
    STATUS_UNVERIFIED_SOURCE,
    STATUS_STALE_CLOCK,
    STATUS_SPARSE_CADENCE,
    STATUS_TRANSIENT_HR,
    STATUS_INSUFFICIENT_CONTEXT,
)

# Competing multi-source correlation policies locked in docs/wearables.md.
POLICY_NAIVE_MIXED = "naive_mixed_merge"
POLICY_UNSTRATIFIED_BRACKET = "unstratified_steady_bracket"
POLICY_SOURCE_STRATIFIED = "source_stratified_steady_bracket"
POLICY_STRATIFIED_TIERED = "stratified_tiered_correlator"

POLICIES = (
    POLICY_NAIVE_MIXED,
    POLICY_UNSTRATIFIED_BRACKET,
    POLICY_SOURCE_STRATIFIED,
    POLICY_STRATIFIED_TIERED,
)

VERIFIED_FINE_SOURCES = (
    "apple_watch_workout",
    "workout_relay",
    "workout_csv",
    "healthkit_watch_workout",
    "health_connect_watch_workout",
)

VERIFIED_COARSE_SOURCES = (
    "apple_watch_desk",
    "healthkit_watch_desk",
    "health_connect_watch_desk",
    "oura_ring_workout",
    "oura_ring_live",
    "oura_ring_daytime",
    "oura_cloud_workout",
    "oura_cloud_daytime",
    "healthkit_oura_workout",
    "healthkit_oura_daytime",
    "health_connect_oura_workout",
    "health_connect_oura_daytime",
)

UNSEPARATED_STORE_TAGS = (
    "mixed_export",
    "mixed",
    "apple_health",
    "apple_health_mixed",
    "health_connect",
    "health_connect_mixed",
)

TIER_FINE_5S = "tier1_fine_workout_5s"
TIER_COARSE_30S = "tier2a_coarse_desk_30s"
TIER_COARSE_60S = "tier2b_coarse_workout_60s"
TIER_COARSE_300S = "tier3_coarse_daytime_300s"
TIER_NONE = "none"

TIER_RANK = {
    TIER_FINE_5S: 4,
    TIER_COARSE_30S: 3,
    TIER_COARSE_60S: 2,
    TIER_COARSE_300S: 1,
    TIER_NONE: 0,
}

UNCERTAINTY_STEADY_WINDOW = (
    "provisional steady-state workout estimate; unpublished Watch look-back interval "
    "uncalibrated against chest strap"
)
UNCERTAINTY_COARSE_VERIFIED = (
    "provisional coarse session mean only (>=30 s cadence); not valid for 20 s window labels; "
    "real hardware calibration still required"
)
UNCERTAINTY_COARSE_UNVERIFIED_STEADINESS = (
    "provisional single/two-sample coarse session context (e.g. Oura ~5 min daytime); "
    "intra-session HR steadiness cannot be verified and reading noise or transients may exceed 5 BPM; "
    "never use as 20 s window ground truth"
)
UNCERTAINTY_NAIVE = (
    "unstratified naive merge across Health store sources; no cadence, steadiness, or sync gate"
)
UNCERTAINTY_WITHHELD = (
    "withheld by multi-source wearable correlator; not used for comparison label"
)
CALIBRATION_NOTE = (
    "Multi-source synthetic correlation contract only; real simultaneous Apple Watch + Oura Ring "
    "hardware verification against an ECG chest strap remains mandatory before removing provisional tags."
)

_EPS_TIME = 1e-6
_EPS_BPM = 1e-6


@dataclasses.dataclass(frozen=True)
class HealthSample:
    """Single heart-rate sample from Apple Health, Health Connect, Oura Cloud, or relay."""

    timestamp_s: float
    bpm: float
    source_id: str = "apple_watch_workout"
    store: str = "apple_health"
    device_model: str = ""
    cadence_hint_s: float | None = None
    arrival_s: float | None = None
    sample_id: str | None = None


@dataclasses.dataclass(frozen=True)
class MultiSourceConfig:
    """Locked parameters for multi-source cadence stratification, dedup, and session correlation."""

    gate_config: sg.GateConfig = dataclasses.field(default_factory=sg.GateConfig)
    verified_fine_sources: tuple[str, ...] = VERIFIED_FINE_SOURCES
    verified_coarse_sources: tuple[str, ...] = VERIFIED_COARSE_SOURCES
    unseparated_store_tags: tuple[str, ...] = UNSEPARATED_STORE_TAGS
    same_tier_conflict_bpm: float = 2.0
    naive_nearest_max_gap_s: float = 150.0
    tier2a_max_median_gap_s: float = 45.0
    tier2b_max_median_gap_s: float = 90.0
    coarse_min_multi_samples: int = 3
    coarse_max_slope_bpm_s: float = 0.032
    coarse_max_spread_bpm: float = 3.8
    coarse_max_half_diff_bpm: float = 4.8
    coarse_max_range_bpm: float = 12.0
    coarse_two_sample_max_jump_bpm: float = 10.0
    tier1_session_min_steady_fraction: float = 0.50
    tier1_session_max_transient_fraction: float = 0.15
    default_sync_grace_s: float = 60.0

    def all_verified_sources(self) -> tuple[str, ...]:
        return self.verified_fine_sources + self.verified_coarse_sources

    def to_dict(self) -> dict[str, object]:
        return {
            "gate_config": self.gate_config.to_dict(),
            "verified_fine_sources": list(self.verified_fine_sources),
            "verified_coarse_sources": list(self.verified_coarse_sources),
            "unseparated_store_tags": list(self.unseparated_store_tags),
            "same_tier_conflict_bpm": self.same_tier_conflict_bpm,
            "naive_nearest_max_gap_s": self.naive_nearest_max_gap_s,
            "tier2a_max_median_gap_s": self.tier2a_max_median_gap_s,
            "tier2b_max_median_gap_s": self.tier2b_max_median_gap_s,
            "coarse_min_multi_samples": self.coarse_min_multi_samples,
            "coarse_max_slope_bpm_s": self.coarse_max_slope_bpm_s,
            "coarse_max_spread_bpm": self.coarse_max_spread_bpm,
            "coarse_max_half_diff_bpm": self.coarse_max_half_diff_bpm,
            "coarse_max_range_bpm": self.coarse_max_range_bpm,
            "coarse_two_sample_max_jump_bpm": self.coarse_two_sample_max_jump_bpm,
            "tier1_session_min_steady_fraction": self.tier1_session_min_steady_fraction,
            "tier1_session_max_transient_fraction": self.tier1_session_max_transient_fraction,
            "default_sync_grace_s": self.default_sync_grace_s,
        }


@dataclasses.dataclass(frozen=True)
class SourceStreamSummary:
    """Deduplicated per-source stream diagnostics within a session."""

    source_id: str
    store: str
    raw_count: int
    dedup_count: int
    exact_duplicates_removed: int
    conflict_timestamps: tuple[float, ...]
    in_session_count: int
    empirical_median_gap_s: float | None
    empirical_max_gap_s: float | None
    session_mean_bpm: float | None
    tier: str
    provenance_class: str  # "verified_fine", "verified_coarse", "unseparated_mixed", "unverified"

    def to_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "store": self.store,
            "raw_count": self.raw_count,
            "dedup_count": self.dedup_count,
            "exact_duplicates_removed": self.exact_duplicates_removed,
            "conflict_count": len(self.conflict_timestamps),
            "in_session_count": self.in_session_count,
            "empirical_median_gap_s": _round_opt(self.empirical_median_gap_s),
            "empirical_max_gap_s": _round_opt(self.empirical_max_gap_s),
            "session_mean_bpm": _round_opt(self.session_mean_bpm),
            "tier": self.tier,
            "provenance_class": self.provenance_class,
        }


@dataclasses.dataclass(frozen=True)
class WindowDecision:
    """Explicit non-silent per-window multi-source correlation decision."""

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
    selected_source: str | None
    source_tier: str
    sample_count: int
    max_gap_s: float | None
    median_gap_s: float | None
    slope_bpm_s: float | None
    spread_bpm: float | None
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
            "selected_source": self.selected_source,
            "source_tier": self.source_tier,
            "sample_count": self.sample_count,
            "max_gap_s": _round_opt(self.max_gap_s),
            "median_gap_s": _round_opt(self.median_gap_s),
            "slope_bpm_s": _round_opt(self.slope_bpm_s),
            "spread_bpm": _round_opt(self.spread_bpm),
            "clock_status": self.clock_status,
        }


@dataclasses.dataclass(frozen=True)
class AuditMetadata:
    """Full provenance, deduplication, and mixed-source audit record."""

    total_input_samples: int
    visible_samples: int
    pending_future_samples: int
    invalid_samples: int
    exact_duplicates_removed: int
    same_source_conflicts: int
    mixed_sources_detected: bool
    detected_sources: tuple[str, ...]
    excluded_sources: tuple[str, ...]
    inter_source_offsets_bpm: Mapping[str, float]
    as_of_s: float | None
    sync_settlement_s: float | None
    streams: tuple[SourceStreamSummary, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "total_input_samples": self.total_input_samples,
            "visible_samples": self.visible_samples,
            "pending_future_samples": self.pending_future_samples,
            "invalid_samples": self.invalid_samples,
            "exact_duplicates_removed": self.exact_duplicates_removed,
            "same_source_conflicts": self.same_source_conflicts,
            "mixed_sources_detected": self.mixed_sources_detected,
            "detected_sources": list(self.detected_sources),
            "excluded_sources": list(self.excluded_sources),
            "inter_source_offsets_bpm": {
                k: _round_opt(v) for k, v in sorted(self.inter_source_offsets_bpm.items())
            },
            "as_of_s": _round_opt(self.as_of_s),
            "sync_settlement_s": _round_opt(self.sync_settlement_s),
            "streams": [s.to_dict() for s in self.streams],
        }


@dataclasses.dataclass(frozen=True)
class SessionCorrelation:
    """Explicit non-silent delayed [session_start, session_end] correlation result."""

    session_start_s: float
    session_end_s: float
    policy: str
    status: str
    reasons: tuple[str, ...]
    session_mean_bpm: float | None
    window_labels_eligible: bool
    steadiness_verified: bool
    provisional: bool
    uncertainty: str
    selected_source: str | None
    source_tier: str
    in_session_sample_count: int
    empirical_median_gap_s: float | None
    session_slope_bpm_s: float | None
    session_spread_bpm: float | None
    clock_status: str
    windows: tuple[WindowDecision, ...]
    audit: AuditMetadata

    def to_dict(self) -> dict[str, object]:
        counts: collections.Counter[str] = collections.Counter(w.status for w in self.windows)
        return {
            "session_start_s": _round_opt(self.session_start_s),
            "session_end_s": _round_opt(self.session_end_s),
            "policy": self.policy,
            "status": self.status,
            "reasons": list(self.reasons),
            "session_mean_bpm": _round_opt(self.session_mean_bpm),
            "window_labels_eligible": self.window_labels_eligible,
            "steadiness_verified": self.steadiness_verified,
            "provisional": self.provisional,
            "uncertainty": self.uncertainty,
            "selected_source": self.selected_source,
            "source_tier": self.source_tier,
            "in_session_sample_count": self.in_session_sample_count,
            "empirical_median_gap_s": _round_opt(self.empirical_median_gap_s),
            "session_slope_bpm_s": _round_opt(self.session_slope_bpm_s),
            "session_spread_bpm": _round_opt(self.session_spread_bpm),
            "clock_status": self.clock_status,
            "window_status_counts": {st: counts[st] for st in ALL_STATUSES if counts[st]},
            "windows": [w.to_dict() for w in self.windows],
            "audit": self.audit.to_dict(),
            "calibration_note": CALIBRATION_NOTE,
        }


def _round_opt(value: float | None, digits: int = 6) -> float | None:
    if value is None:
        return None
    if not math.isfinite(value):
        raise ValueError(f"Non-finite correlator value: {value!r}")
    return round(float(value), digits)


def _median_sorted(values: list[float]) -> float:
    n = len(values)
    mid = n // 2
    if n % 2:
        return values[mid]
    return 0.5 * (values[mid - 1] + values[mid])


def _is_valid_sample(sample: HealthSample) -> bool:
    if (
        not isinstance(sample.timestamp_s, (int, float))
        or not isinstance(sample.bpm, (int, float))
        or not math.isfinite(sample.timestamp_s)
        or not math.isfinite(sample.bpm)
        or sample.bpm <= 0.0
        or sample.bpm > 300.0
    ):
        return False
    if sample.arrival_s is not None:
        if not isinstance(sample.arrival_s, (int, float)) or not math.isfinite(sample.arrival_s):
            return False
    return True


def _provenance_class(source_id: str, cfg: MultiSourceConfig) -> str:
    if source_id in cfg.verified_fine_sources:
        return "verified_fine"
    if source_id in cfg.verified_coarse_sources:
        return "verified_coarse"
    if source_id in cfg.unseparated_store_tags:
        return "unseparated_mixed"
    return "unverified"


def _compute_regression_stats(
    samples: Sequence[HealthSample],
) -> tuple[float | None, float | None, float | None, float | None]:
    """Return (mean, slope_bpm_s, sample_std, half_diff) for time-sorted samples."""
    n = len(samples)
    if n == 0:
        return None, None, None, None
    t0 = samples[0].timestamp_s
    y0 = samples[0].bpm
    if n == 1:
        return y0, None, None, None

    st = 0.0
    st2 = 0.0
    sy = 0.0
    sy2 = 0.0
    sty = 0.0
    for s in samples:
        dt = s.timestamp_s - t0
        dy = s.bpm - y0
        st += dt
        st2 += dt * dt
        sy += dy
        sy2 += dy * dy
        sty += dt * dy

    mean_y = y0 + sy / n
    sxx = st2 - (st * st) / n
    syy = sy2 - (sy * sy) / n
    sxy = sty - (st * sy) / n
    slope = (sxy / sxx) if sxx > 1e-12 else 0.0
    std = math.sqrt(max(0.0, syy) / (n - 1))

    mid = n // 2
    first_half = math.fsum(s.bpm for s in samples[:mid]) / mid
    second_half = math.fsum(s.bpm for s in samples[mid:]) / (n - mid)
    half_diff = abs(first_half - second_half)
    return mean_y, slope, std, half_diff


def _gap_stats_for_times(dates: Sequence[float]) -> tuple[float | None, float | None]:
    if len(dates) < 2:
        return None, None
    gaps = [dates[i + 1] - dates[i] for i in range(len(dates) - 1)]
    max_gap = max(gaps)
    gaps.sort()
    return _median_sorted(gaps), max_gap


def _deduplicate_single_source(
    samples: Sequence[HealthSample],
) -> tuple[list[HealthSample], int, tuple[float, ...]]:
    """Deduplicate exact replays and detect same-source timestamp/sample_id conflicts."""
    if not samples:
        return [], 0, ()

    ordered = sorted(
        samples,
        key=lambda s: (float(s.timestamp_s), float(s.bpm), s.sample_id or ""),
    )

    deduped: list[HealthSample] = []
    exact_dups = 0
    conflicts: set[float] = set()
    seen_ids: dict[str, tuple[float, float]] = {}

    # Check sample_id consistency first and collapse exact sample_id replays.
    stage1: list[HealthSample] = []
    for item in ordered:
        if item.sample_id is not None:
            prev = seen_ids.get(item.sample_id)
            if prev is not None:
                if abs(prev[0] - item.timestamp_s) <= _EPS_TIME and abs(prev[1] - item.bpm) <= _EPS_BPM:
                    exact_dups += 1
                    continue
                conflicts.add(float(item.timestamp_s))
                conflicts.add(float(prev[0]))
            else:
                seen_ids[item.sample_id] = (float(item.timestamp_s), float(item.bpm))
        stage1.append(item)

    i = 0
    n = len(stage1)
    while i < n:
        t_ref = stage1[i].timestamp_s
        j = i + 1
        while j < n and abs(stage1[j].timestamp_s - t_ref) <= _EPS_TIME:
            j += 1
        if j == i + 1:
            deduped.append(stage1[i])
        else:
            ref_bpm = stage1[i].bpm
            all_match = all(abs(stage1[k].bpm - ref_bpm) <= _EPS_BPM for k in range(i + 1, j))
            if all_match:
                exact_dups += (j - i - 1)
                deduped.append(stage1[i])
            else:
                conflicts.add(float(t_ref))
                deduped.append(stage1[i])
        i = j

    return deduped, exact_dups, tuple(sorted(conflicts))


def _classify_stream_tier(
    provenance_class: str,
    deduped: Sequence[HealthSample],
    session_start_s: float,
    session_end_s: float,
    cfg: MultiSourceConfig,
) -> tuple[str, int, float | None, float | None, float | None]:
    """Measure empirical cadence inside the session span and assign resolution tier."""
    in_session = [
        s for s in deduped if session_start_s - _EPS_TIME <= s.timestamp_s <= session_end_s + _EPS_TIME
    ]
    in_count = len(in_session)
    session_mean = (
        math.fsum(s.bpm for s in in_session) / in_count if in_count > 0 else None
    )

    # Measure empirical cadence over [session_start - pre, session_end + post] if available,
    # falling back to in-session samples or whole stream so sparse 300 s cadence is measured honestly.
    span_lo = session_start_s - cfg.gate_config.bracket_pre_s
    span_hi = session_end_s + cfg.gate_config.bracket_post_s
    span_samples = [s for s in deduped if span_lo - _EPS_TIME <= s.timestamp_s <= span_hi + _EPS_TIME]
    if len(span_samples) >= 2:
        med_gap, max_gap = _gap_stats_for_times([s.timestamp_s for s in span_samples])
    elif len(deduped) >= 2:
        med_gap, max_gap = _gap_stats_for_times([s.timestamp_s for s in deduped])
    else:
        med_gap, max_gap = None, None

    if in_count == 0 or provenance_class not in ("verified_fine", "verified_coarse"):
        return TIER_NONE, in_count, med_gap, max_gap, session_mean

    # Only verified fine workout sources whose empirical cadence meets the fine workout bar qualify for Tier 1.
    if (
        provenance_class == "verified_fine"
        and med_gap is not None
        and med_gap <= cfg.gate_config.workout_median_gap_s
        and len(span_samples) >= cfg.gate_config.bracket_min_samples
    ):
        return TIER_FINE_5S, in_count, med_gap, max_gap, session_mean

    if in_count >= cfg.coarse_min_multi_samples and med_gap is not None:
        if med_gap <= cfg.tier2a_max_median_gap_s:
            return TIER_COARSE_30S, in_count, med_gap, max_gap, session_mean
        if med_gap <= cfg.tier2b_max_median_gap_s:
            return TIER_COARSE_60S, in_count, med_gap, max_gap, session_mean

    return TIER_COARSE_300S, in_count, med_gap, max_gap, session_mean


def deduplicate_and_stratify(
    samples: Iterable[HealthSample],
    session_start_s: float,
    session_end_s: float,
    *,
    as_of_s: float | None = None,
    config: MultiSourceConfig | None = None,
) -> tuple[dict[str, list[HealthSample]], dict[str, SourceStreamSummary], dict[str, int]]:
    """Filter valid/visible records, stratify by source_id, deduplicate exact replays, and summarize."""
    cfg = config if config is not None else MultiSourceConfig()
    total_input = 0
    invalid = 0
    pending_future = 0
    grouped: dict[str, list[HealthSample]] = collections.defaultdict(list)

    for item in samples:
        total_input += 1
        if not _is_valid_sample(item):
            invalid += 1
            continue
        if as_of_s is not None and item.arrival_s is not None and item.arrival_s > as_of_s + _EPS_TIME:
            pending_future += 1
            continue
        grouped[str(item.source_id)].append(item)

    stratified: dict[str, list[HealthSample]] = {}
    summaries: dict[str, SourceStreamSummary] = {}
    total_dups = 0
    total_conflicts = 0

    for source_id in sorted(grouped.keys()):
        raw_list = grouped[source_id]
        deduped, dups, conflicts = _deduplicate_single_source(raw_list)
        total_dups += dups
        total_conflicts += len(conflicts)
        pclass = _provenance_class(source_id, cfg)
        tier, in_count, med_gap, max_gap, s_mean = _classify_stream_tier(
            pclass, deduped, session_start_s, session_end_s, cfg
        )
        store = raw_list[0].store if raw_list else ""
        stratified[source_id] = deduped
        summaries[source_id] = SourceStreamSummary(
            source_id=source_id,
            store=store,
            raw_count=len(raw_list),
            dedup_count=len(deduped),
            exact_duplicates_removed=dups,
            conflict_timestamps=conflicts,
            in_session_count=in_count,
            empirical_median_gap_s=med_gap,
            empirical_max_gap_s=max_gap,
            session_mean_bpm=s_mean,
            tier=tier,
            provenance_class=pclass,
        )

    counters = {
        "total_input": total_input,
        "visible": total_input - invalid - pending_future,
        "pending_future": pending_future,
        "invalid": invalid,
        "exact_duplicates_removed": total_dups,
        "same_source_conflicts": total_conflicts,
    }
    return stratified, summaries, counters


def _normalize_windows(
    windows: Sequence[Union[sg.WindowSpec, tuple[float, float]]] | None,
    session_start_s: float,
    session_end_s: float,
    window_s: float = 20.0,
    step_s: float = 20.0,
) -> list[sg.WindowSpec]:
    if windows is not None:
        return [
            w if isinstance(w, sg.WindowSpec) else sg.WindowSpec(float(w[0]), float(w[1]))
            for w in windows
        ]
    out: list[sg.WindowSpec] = []
    t = session_start_s
    while t + window_s <= session_end_s + _EPS_TIME:
        out.append(sg.WindowSpec(t, t + window_s))
        t += step_s
    return out


def _map_steady_gate_status(status: str) -> str:
    if status == sg.STATUS_STEADY:
        return STATUS_STEADY_WINDOW
    return status


def _check_clock(clock: sg.ClockState | None, cfg: MultiSourceConfig) -> tuple[bool, tuple[str, ...], str]:
    if clock is None:
        return False, ("clock_missing",), "missing"
    reasons: list[str] = []
    if clock.status != "ok":
        reasons.append(f"clock_status_{clock.status or 'unknown'}")
    if (
        not isinstance(clock.uncertainty_s, (int, float))
        or not math.isfinite(clock.uncertainty_s)
        or clock.uncertainty_s < 0.0
        or clock.uncertainty_s > cfg.gate_config.max_clock_uncertainty_s
    ):
        reasons.append("clock_uncertainty_exceeded")
    if (
        not isinstance(clock.age_s, (int, float))
        or not math.isfinite(clock.age_s)
        or clock.age_s < 0.0
        or clock.age_s > cfg.gate_config.max_clock_age_s
    ):
        reasons.append("clock_age_exceeded")
    return not reasons, tuple(reasons), clock.status


def _make_audit(
    counters: Mapping[str, int],
    summaries: Mapping[str, SourceStreamSummary],
    selected_source: str | None,
    as_of_s: float | None,
    sync_settlement_s: float | None,
) -> AuditMetadata:
    detected = tuple(sorted(summaries.keys()))
    mixed = len(detected) > 1 or any(
        s.provenance_class == "unseparated_mixed" for s in summaries.values()
    )
    excluded = tuple(s for s in detected if s != selected_source)
    offsets: dict[str, float] = {}
    if selected_source is not None and selected_source in summaries:
        base_mean = summaries[selected_source].session_mean_bpm
        if base_mean is not None:
            for src in excluded:
                other_mean = summaries[src].session_mean_bpm
                if other_mean is not None:
                    offsets[src] = other_mean - base_mean
    return AuditMetadata(
        total_input_samples=counters["total_input"],
        visible_samples=counters["visible"],
        pending_future_samples=counters["pending_future"],
        invalid_samples=counters["invalid"],
        exact_duplicates_removed=counters["exact_duplicates_removed"],
        same_source_conflicts=counters["same_source_conflicts"],
        mixed_sources_detected=mixed,
        detected_sources=detected,
        excluded_sources=excluded,
        inter_source_offsets_bpm=offsets,
        as_of_s=as_of_s,
        sync_settlement_s=sync_settlement_s,
        streams=tuple(summaries[k] for k in detected),
    )


def _correlate_naive_mixed(
    specs: list[sg.WindowSpec],
    stratified: dict[str, list[HealthSample]],
    summaries: dict[str, SourceStreamSummary],
    counters: dict[str, int],
    session_start_s: float,
    session_end_s: float,
    clock: sg.ClockState | None,
    as_of_s: float | None,
    sync_settlement_s: float | None,
    cfg: MultiSourceConfig,
) -> SessionCorrelation:
    """Baseline 1: naive unstratified merge across all visible Health store records."""
    cstatus = clock.status if clock is not None else "missing"
    merged: list[HealthSample] = []
    for stream in stratified.values():
        merged.extend(stream)
    merged.sort(key=lambda s: (s.timestamp_s, s.bpm))

    dates = [s.timestamp_s for s in merged]
    bpms = [s.bpm for s in merged]

    in_lo = bisect.bisect_left(dates, session_start_s - _EPS_TIME)
    in_hi = bisect.bisect_right(dates, session_end_s + _EPS_TIME)
    sess_samples = merged[in_lo:in_hi]
    sess_dates = dates[in_lo:in_hi]
    sess_bpms = bpms[in_lo:in_hi]

    win_decisions: list[WindowDecision] = []
    for w in specs:
        lo = bisect.bisect_left(dates, w.start_s - _EPS_TIME)
        hi = bisect.bisect_right(dates, w.end_s + _EPS_TIME)
        if hi > lo:
            vals = bpms[lo:hi]
            lbl = math.fsum(vals) / len(vals)
            win_decisions.append(
                WindowDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_NAIVE_MIXED,
                    status=STATUS_STEADY_WINDOW,
                    reasons=(),
                    label_bpm=lbl,
                    interval_low_bpm=min(vals),
                    interval_high_bpm=max(vals),
                    provisional=True,
                    uncertainty=UNCERTAINTY_NAIVE,
                    selected_source="merged_all",
                    source_tier="unstratified",
                    sample_count=len(vals),
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    clock_status=cstatus,
                )
            )
        elif sess_dates:
            mid_t = 0.5 * (w.start_s + w.end_s)
            pos = bisect.bisect_left(sess_dates, mid_t)
            best_dist = math.inf
            best_val = None
            for cand in (pos - 1, pos):
                if 0 <= cand < len(sess_dates):
                    dist = abs(sess_dates[cand] - mid_t)
                    if dist < best_dist:
                        best_dist = dist
                        best_val = sess_bpms[cand]
            if best_val is not None and best_dist <= cfg.naive_nearest_max_gap_s:
                win_decisions.append(
                    WindowDecision(
                        start_s=w.start_s,
                        end_s=w.end_s,
                        policy=POLICY_NAIVE_MIXED,
                        status=STATUS_STEADY_WINDOW,
                        reasons=("nearest_in_session_fallback",),
                        label_bpm=best_val,
                        interval_low_bpm=best_val,
                        interval_high_bpm=best_val,
                        provisional=True,
                        uncertainty=UNCERTAINTY_NAIVE,
                        selected_source="merged_all",
                        source_tier="unstratified",
                        sample_count=1,
                        max_gap_s=None,
                        median_gap_s=None,
                        slope_bpm_s=None,
                        spread_bpm=None,
                        clock_status=cstatus,
                    )
                )
                continue
            win_decisions.append(
                WindowDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_NAIVE_MIXED,
                    status=STATUS_INSUFFICIENT_CONTEXT,
                    reasons=("no_sample_in_session",),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    selected_source=None,
                    source_tier=TIER_NONE,
                    sample_count=0,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    clock_status=cstatus,
                )
            )
        else:
            win_decisions.append(
                WindowDecision(
                    start_s=w.start_s,
                    end_s=w.end_s,
                    policy=POLICY_NAIVE_MIXED,
                    status=STATUS_INSUFFICIENT_CONTEXT,
                    reasons=("no_sample_in_session",),
                    label_bpm=None,
                    interval_low_bpm=None,
                    interval_high_bpm=None,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    selected_source=None,
                    source_tier=TIER_NONE,
                    sample_count=0,
                    max_gap_s=None,
                    median_gap_s=None,
                    slope_bpm_s=None,
                    spread_bpm=None,
                    clock_status=cstatus,
                )
            )

    med_gap, _ = _gap_stats_for_times(sess_dates)
    s_mean, s_slope, s_std, _ = _compute_regression_stats(sess_samples)
    if s_mean is not None:
        s_status = STATUS_STEADY_WINDOW
        s_reasons: tuple[str, ...] = ()
        s_elig = True
        s_unc = UNCERTAINTY_NAIVE
    else:
        s_status = STATUS_INSUFFICIENT_CONTEXT
        s_reasons = ("no_sample_in_session",)
        s_elig = False
        s_unc = UNCERTAINTY_WITHHELD

    audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
    return SessionCorrelation(
        session_start_s=session_start_s,
        session_end_s=session_end_s,
        policy=POLICY_NAIVE_MIXED,
        status=s_status,
        reasons=s_reasons,
        session_mean_bpm=s_mean,
        window_labels_eligible=s_elig,
        steadiness_verified=False,
        provisional=True,
        uncertainty=s_unc,
        selected_source="merged_all" if s_mean is not None else None,
        source_tier="unstratified" if s_mean is not None else TIER_NONE,
        in_session_sample_count=len(sess_samples),
        empirical_median_gap_s=med_gap,
        session_slope_bpm_s=s_slope,
        session_spread_bpm=s_std,
        clock_status=cstatus,
        windows=tuple(win_decisions),
        audit=audit,
    )


def _correlate_unstratified_bracket(
    specs: list[sg.WindowSpec],
    stratified: dict[str, list[HealthSample]],
    summaries: dict[str, SourceStreamSummary],
    counters: dict[str, int],
    session_start_s: float,
    session_end_s: float,
    clock: sg.ClockState | None,
    as_of_s: float | None,
    sync_settlement_s: float | None,
    cfg: MultiSourceConfig,
) -> SessionCorrelation:
    """Baseline 2: runs conservative_bracket_gate on pooled unstratified Health store stream."""
    merged: list[HealthSample] = []
    for stream in stratified.values():
        merged.extend(stream)
    merged.sort(key=lambda s: (s.timestamp_s, s.bpm))

    # Collapse exact timestamp collisions across sources to simulate naive pooled feed into bracket gate.
    watch_samples: list[sg.WatchSample] = []
    i = 0
    n = len(merged)
    while i < n:
        t_ref = merged[i].timestamp_s
        j = i + 1
        while j < n and abs(merged[j].timestamp_s - t_ref) <= _EPS_TIME:
            j += 1
        avg_bpm = math.fsum(merged[k].bpm for k in range(i, j)) / (j - i)
        watch_samples.append(sg.WatchSample(t_ref, avg_bpm, "workout_relay"))
        i = j

    raw_decs = sg.classify_windows(
        specs,
        watch_samples,
        policy=sg.POLICY_CONSERVATIVE_BRACKET,
        source="workout_relay",
        clock=clock,
        config=cfg.gate_config,
    )

    win_decisions: list[WindowDecision] = []
    for d in raw_decs:
        st = _map_steady_gate_status(d.status)
        win_decisions.append(
            WindowDecision(
                start_s=d.start_s,
                end_s=d.end_s,
                policy=POLICY_UNSTRATIFIED_BRACKET,
                status=st,
                reasons=d.reasons,
                label_bpm=d.label_bpm,
                interval_low_bpm=d.interval_low_bpm,
                interval_high_bpm=d.interval_high_bpm,
                provisional=True,
                uncertainty=UNCERTAINTY_STEADY_WINDOW if st == STATUS_STEADY_WINDOW else UNCERTAINTY_WITHHELD,
                selected_source="merged_all" if st == STATUS_STEADY_WINDOW else None,
                source_tier="unstratified" if st == STATUS_STEADY_WINDOW else TIER_NONE,
                sample_count=d.sample_count,
                max_gap_s=d.max_gap_s,
                median_gap_s=d.median_gap_s,
                slope_bpm_s=d.slope_bpm_s,
                spread_bpm=d.spread_bpm,
                clock_status=d.clock_status,
            )
        )

    in_sess = [
        s for s in merged if session_start_s - _EPS_TIME <= s.timestamp_s <= session_end_s + _EPS_TIME
    ]
    med_gap, _ = _gap_stats_for_times([s.timestamp_s for s in in_sess])
    _, s_slope, s_std, _ = _compute_regression_stats(in_sess)
    accepted = [w.label_bpm for w in win_decisions if w.status == STATUS_STEADY_WINDOW and w.label_bpm is not None]
    cstatus = clock.status if clock is not None else "missing"

    if accepted:
        s_status = STATUS_STEADY_WINDOW
        s_reasons: tuple[str, ...] = ()
        s_mean: float | None = math.fsum(accepted) / len(accepted)
        s_elig = True
        s_verified = True
        s_unc = UNCERTAINTY_STEADY_WINDOW
    else:
        counts = collections.Counter(w.status for w in win_decisions)
        s_status = counts.most_common(1)[0][0] if counts else STATUS_INSUFFICIENT_CONTEXT
        s_reasons = ("no_accepted_steady_windows",)
        s_mean = None
        s_elig = False
        s_verified = False
        s_unc = UNCERTAINTY_WITHHELD

    audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
    return SessionCorrelation(
        session_start_s=session_start_s,
        session_end_s=session_end_s,
        policy=POLICY_UNSTRATIFIED_BRACKET,
        status=s_status,
        reasons=s_reasons,
        session_mean_bpm=s_mean,
        window_labels_eligible=s_elig,
        steadiness_verified=s_verified,
        provisional=True,
        uncertainty=s_unc,
        selected_source="merged_all" if accepted else None,
        source_tier="unstratified" if accepted else TIER_NONE,
        in_session_sample_count=len(in_sess),
        empirical_median_gap_s=med_gap,
        session_slope_bpm_s=s_slope,
        session_spread_bpm=s_std,
        clock_status=cstatus,
        windows=tuple(win_decisions),
        audit=audit,
    )


def _uniform_withheld_windows(
    specs: list[sg.WindowSpec],
    policy: str,
    status: str,
    reasons: tuple[str, ...],
    cstatus: str,
    selected_source: str | None = None,
    source_tier: str = TIER_NONE,
) -> tuple[WindowDecision, ...]:
    return tuple(
        WindowDecision(
            start_s=w.start_s,
            end_s=w.end_s,
            policy=policy,
            status=status,
            reasons=reasons,
            label_bpm=None,
            interval_low_bpm=None,
            interval_high_bpm=None,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=selected_source,
            source_tier=source_tier,
            sample_count=0,
            max_gap_s=None,
            median_gap_s=None,
            slope_bpm_s=None,
            spread_bpm=None,
            clock_status=cstatus,
        )
        for w in specs
    )


def _evaluate_tier1_stream(
    specs: list[sg.WindowSpec],
    source_id: str,
    stream: list[HealthSample],
    summary: SourceStreamSummary,
    policy: str,
    clock: sg.ClockState,
    as_of_s: float | None,
    sync_settlement_s: float | None,
    cfg: MultiSourceConfig,
) -> tuple[list[WindowDecision], bool]:
    """Run conservative_bracket_gate on one verified Tier 1 fine workout stream."""
    # Preserve conflict timestamps by duplicating conflicting records with a distinct BPM so
    # steady_gate.SampleIndex flags conflicting_duplicate_timestamp only on overlapping brackets.
    wsamples: list[sg.WatchSample] = [
        sg.WatchSample(s.timestamp_s, s.bpm, "workout_relay") for s in stream
    ]
    for c_ts in summary.conflict_timestamps:
        wsamples.append(sg.WatchSample(c_ts, 299.0, "workout_relay"))

    raw = sg.classify_windows(
        specs,
        wsamples,
        policy=sg.POLICY_CONSERVATIVE_BRACKET,
        source="workout_relay",
        clock=clock,
        config=cfg.gate_config,
    )
    out: list[WindowDecision] = []
    any_pending = False
    for d in raw:
        st = _map_steady_gate_status(d.status)
        reasons = d.reasons
        if (
            st == STATUS_INSUFFICIENT_CONTEXT
            and as_of_s is not None
            and sync_settlement_s is not None
            and as_of_s < sync_settlement_s - _EPS_TIME
            and "waiting_post_bracket" in reasons
        ):
            st = STATUS_PENDING_SYNC
            reasons = ("awaiting_post_bracket_sync",)
            any_pending = True
        out.append(
            WindowDecision(
                start_s=d.start_s,
                end_s=d.end_s,
                policy=policy,
                status=st,
                reasons=reasons,
                label_bpm=d.label_bpm,
                interval_low_bpm=d.interval_low_bpm,
                interval_high_bpm=d.interval_high_bpm,
                provisional=True,
                uncertainty=UNCERTAINTY_STEADY_WINDOW if st == STATUS_STEADY_WINDOW else UNCERTAINTY_WITHHELD,
                selected_source=source_id,
                source_tier=TIER_FINE_5S,
                sample_count=d.sample_count,
                max_gap_s=d.max_gap_s,
                median_gap_s=d.median_gap_s,
                slope_bpm_s=d.slope_bpm_s,
                spread_bpm=d.spread_bpm,
                clock_status=d.clock_status,
            )
        )
    return out, any_pending


def _has_conflict_in_span(
    conflict_timestamps: tuple[float, ...], lo_s: float, hi_s: float
) -> bool:
    for ts in conflict_timestamps:
        if lo_s - _EPS_TIME <= ts <= hi_s + _EPS_TIME:
            return True
    return False


def _evaluate_coarse_session(
    source_id: str,
    stream: list[HealthSample],
    summary: SourceStreamSummary,
    session_start_s: float,
    session_end_s: float,
    cfg: MultiSourceConfig,
) -> tuple[str, tuple[str, ...], float | None, bool, str, float | None, float | None]:
    """Classify one verified coarse stream at [session_start, session_end] granularity."""
    in_sess = [
        s for s in stream if session_start_s - _EPS_TIME <= s.timestamp_s <= session_end_s + _EPS_TIME
    ]
    n = len(in_sess)
    if n == 0:
        return (
            STATUS_INSUFFICIENT_CONTEXT,
            ("no_readings_in_session",),
            None,
            False,
            UNCERTAINTY_WITHHELD,
            None,
            None,
        )

    if _has_conflict_in_span(summary.conflict_timestamps, session_start_s, session_end_s):
        return (
            STATUS_UNVERIFIED_SOURCE,
            ("same_source_conflicting_duplicate",),
            None,
            False,
            UNCERTAINTY_WITHHELD,
            None,
            None,
        )

    mean_bpm, slope, spread, half_diff = _compute_regression_stats(in_sess)
    assert mean_bpm is not None

    if n >= cfg.coarse_min_multi_samples:
        vals = [s.bpm for s in in_sess]
        bpm_range = max(vals) - min(vals)
        hr_reasons: list[str] = []
        if slope is not None and abs(slope) > cfg.coarse_max_slope_bpm_s:
            hr_reasons.append("session_slope_exceeded")
        if spread is not None and spread > cfg.coarse_max_spread_bpm:
            hr_reasons.append("session_spread_exceeded")
        if half_diff is not None and half_diff > cfg.coarse_max_half_diff_bpm:
            hr_reasons.append("session_half_diff_exceeded")
        if bpm_range > cfg.coarse_max_range_bpm:
            hr_reasons.append("session_range_exceeded")
        if hr_reasons:
            return (
                STATUS_TRANSIENT_HR,
                tuple(hr_reasons),
                None,
                False,
                UNCERTAINTY_WITHHELD,
                slope,
                spread,
            )
        tier_tag = "coarse_cadence_30s_desk" if summary.tier == TIER_COARSE_30S else "coarse_cadence_ge_60s"
        return (
            STATUS_COARSE_SESSION,
            (tier_tag, "window_labels_not_eligible"),
            mean_bpm,
            True,
            UNCERTAINTY_COARSE_VERIFIED,
            slope,
            spread,
        )

    # 1 or 2 samples (e.g. Oura 300 s daytime): cannot verify intra-session steadiness.
    if n == 2 and abs(in_sess[1].bpm - in_sess[0].bpm) > cfg.coarse_two_sample_max_jump_bpm:
        return (
            STATUS_TRANSIENT_HR,
            ("coarse_two_sample_jump_exceeded",),
            None,
            False,
            UNCERTAINTY_WITHHELD,
            slope,
            spread,
        )
    unver_reason = (
        "single_sample_steadiness_unverified" if n == 1 else "two_sample_steadiness_unverified"
    )
    return (
        STATUS_COARSE_SESSION,
        ("coarse_cadence_ge_60s", unver_reason, "window_labels_not_eligible"),
        mean_bpm,
        False,
        UNCERTAINTY_COARSE_UNVERIFIED_STEADINESS,
        slope,
        spread,
    )


def _correlate_stratified(
    policy: str,
    specs: list[sg.WindowSpec],
    stratified: dict[str, list[HealthSample]],
    summaries: dict[str, SourceStreamSummary],
    counters: dict[str, int],
    session_start_s: float,
    session_end_s: float,
    clock: sg.ClockState | None,
    as_of_s: float | None,
    sync_settlement_s: float | None,
    cfg: MultiSourceConfig,
) -> SessionCorrelation:
    """Policies 3 & 4: source-stratified steady bracket (fine-only vs tiered coarse session)."""
    allow_coarse_session = policy == POLICY_STRATIFIED_TIERED
    clock_ok, clock_reasons, cstatus = _check_clock(clock, cfg)

    if not clock_ok:
        audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=STATUS_STALE_CLOCK,
            reasons=clock_reasons,
            session_mean_bpm=None,
            window_labels_eligible=False,
            steadiness_verified=False,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=None,
            source_tier=TIER_NONE,
            in_session_sample_count=0,
            empirical_median_gap_s=None,
            session_slope_bpm_s=None,
            session_spread_bpm=None,
            clock_status=cstatus,
            windows=_uniform_withheld_windows(specs, policy, STATUS_STALE_CLOCK, clock_reasons, cstatus),
            audit=audit,
        )

    assert clock is not None

    # Check if sync has not yet settled and we have zero visible samples.
    sync_pending = (
        as_of_s is not None
        and sync_settlement_s is not None
        and as_of_s < sync_settlement_s - _EPS_TIME
    )

    if not summaries:
        st = STATUS_PENDING_SYNC if sync_pending else STATUS_INSUFFICIENT_CONTEXT
        rs = ("awaiting_wearable_sync",) if sync_pending else ("no_samples_available",)
        audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=st,
            reasons=rs,
            session_mean_bpm=None,
            window_labels_eligible=False,
            steadiness_verified=False,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=None,
            source_tier=TIER_NONE,
            in_session_sample_count=0,
            empirical_median_gap_s=None,
            session_slope_bpm_s=None,
            session_spread_bpm=None,
            clock_status=cstatus,
            windows=_uniform_withheld_windows(specs, policy, st, rs, cstatus),
            audit=audit,
        )

    # Check provenance classes of present streams.
    verified_ids = [
        sid for sid, s in summaries.items() if s.provenance_class in ("verified_fine", "verified_coarse")
    ]
    unseparated_ids = [
        sid for sid, s in summaries.items() if s.provenance_class == "unseparated_mixed"
    ]
    unverified_ids = [
        sid for sid, s in summaries.items() if s.provenance_class == "unverified"
    ]

    # Fail closed if any unseparated mixed export tag is present without clean verified separation,
    # or if ONLY unverified sources are present.
    if unseparated_ids and not verified_ids:
        reasons = ("unseparated_health_store_export",)
        audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=STATUS_MIXED_SOURCES,
            reasons=reasons,
            session_mean_bpm=None,
            window_labels_eligible=False,
            steadiness_verified=False,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=None,
            source_tier=TIER_NONE,
            in_session_sample_count=0,
            empirical_median_gap_s=None,
            session_slope_bpm_s=None,
            session_spread_bpm=None,
            clock_status=cstatus,
            windows=_uniform_withheld_windows(specs, policy, STATUS_MIXED_SOURCES, reasons, cstatus),
            audit=audit,
        )

    if not verified_ids and unverified_ids:
        reasons = tuple(f"unverified_source_{sid or 'empty'}" for sid in sorted(unverified_ids))
        audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=STATUS_UNVERIFIED_SOURCE,
            reasons=reasons,
            session_mean_bpm=None,
            window_labels_eligible=False,
            steadiness_verified=False,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=None,
            source_tier=TIER_NONE,
            in_session_sample_count=0,
            empirical_median_gap_s=None,
            session_slope_bpm_s=None,
            session_spread_bpm=None,
            clock_status=cstatus,
            windows=_uniform_withheld_windows(specs, policy, STATUS_UNVERIFIED_SOURCE, reasons, cstatus),
            audit=audit,
        )

    # Identify active verified streams by measured tier.
    tier1_ids = [sid for sid in verified_ids if summaries[sid].tier == TIER_FINE_5S]

    # Case 1: One or more verified Tier 1 (5 s workout) streams qualify.
    if tier1_ids:
        per_src_windows: dict[str, list[WindowDecision]] = {}
        any_pending_t1 = False
        for sid in sorted(tier1_ids):
            wdecs, pend = _evaluate_tier1_stream(
                specs,
                sid,
                stratified[sid],
                summaries[sid],
                policy,
                clock,
                as_of_s,
                sync_settlement_s,
                cfg,
            )
            per_src_windows[sid] = wdecs
            any_pending_t1 = any_pending_t1 or pend

        if len(tier1_ids) == 1:
            primary_id = tier1_ids[0]
            final_windows = per_src_windows[primary_id]
        else:
            # Multiple Tier 1 streams: check per-window agreement within same_tier_conflict_bpm.
            sorted_t1 = sorted(tier1_ids)
            primary_id = sorted_t1[0]
            final_windows = []
            for idx, w in enumerate(specs):
                cands = [per_src_windows[sid][idx] for sid in sorted_t1]
                steady_cands = [c for c in cands if c.status == STATUS_STEADY_WINDOW and c.label_bpm is not None]
                if len(steady_cands) >= 2:
                    bpms_w = [c.label_bpm for c in steady_cands if c.label_bpm is not None]
                    if max(bpms_w) - min(bpms_w) > cfg.same_tier_conflict_bpm:
                        final_windows.append(
                            WindowDecision(
                                start_s=w.start_s,
                                end_s=w.end_s,
                                policy=policy,
                                status=STATUS_MIXED_SOURCES,
                                reasons=("same_tier_source_disagreement",),
                                label_bpm=None,
                                interval_low_bpm=min(bpms_w),
                                interval_high_bpm=max(bpms_w),
                                provisional=True,
                                uncertainty=UNCERTAINTY_WITHHELD,
                                selected_source=None,
                                source_tier=TIER_FINE_5S,
                                sample_count=sum(c.sample_count for c in steady_cands),
                                max_gap_s=None,
                                median_gap_s=None,
                                slope_bpm_s=None,
                                spread_bpm=None,
                                clock_status=cstatus,
                            )
                        )
                        continue
                # If no disagreement, prefer first steady candidate or primary stream decision.
                final_windows.append(steady_cands[0] if steady_cands else cands[0])

        # Session-level summary for Tier 1.
        # Check same-tier session conflict if multiple Tier 1 streams exist.
        if len(tier1_ids) >= 2:
            t1_means = [
                summaries[sid].session_mean_bpm
                for sid in tier1_ids
                if summaries[sid].session_mean_bpm is not None
            ]
            if len(t1_means) >= 2 and max(t1_means) - min(t1_means) > cfg.same_tier_conflict_bpm:
                audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
                return SessionCorrelation(
                    session_start_s=session_start_s,
                    session_end_s=session_end_s,
                    policy=policy,
                    status=STATUS_MIXED_SOURCES,
                    reasons=("same_tier_source_disagreement",),
                    session_mean_bpm=None,
                    window_labels_eligible=False,
                    steadiness_verified=False,
                    provisional=True,
                    uncertainty=UNCERTAINTY_WITHHELD,
                    selected_source=None,
                    source_tier=TIER_FINE_5S,
                    in_session_sample_count=sum(summaries[sid].in_session_count for sid in tier1_ids),
                    empirical_median_gap_s=summaries[primary_id].empirical_median_gap_s,
                    session_slope_bpm_s=None,
                    session_spread_bpm=None,
                    clock_status=cstatus,
                    windows=tuple(final_windows),
                    audit=audit,
                )

        p_sum = summaries[primary_id]
        p_stream = stratified[primary_id]
        in_sess = [
            s for s in p_stream
            if session_start_s - _EPS_TIME <= s.timestamp_s <= session_end_s + _EPS_TIME
        ]
        s_mean_raw, s_slope, s_std, s_half = _compute_regression_stats(in_sess)

        evaluable = [
            w for w in final_windows
            if w.status not in (STATUS_INSUFFICIENT_CONTEXT, STATUS_PENDING_SYNC)
        ]
        steady_wins = [w for w in evaluable if w.status == STATUS_STEADY_WINDOW and w.label_bpm is not None]
        transient_wins = [w for w in evaluable if w.status == STATUS_TRANSIENT_HR]
        unver_wins = [w for w in evaluable if w.status == STATUS_UNVERIFIED_SOURCE]

        p_max_ts = p_stream[-1].timestamp_s if p_stream else -math.inf
        session_post_pending = (
            sync_pending and p_max_ts < (session_end_s + cfg.gate_config.bracket_post_s - _EPS_TIME)
        )

        if any_pending_t1 or session_post_pending:
            s_status = STATUS_PENDING_SYNC
            s_reasons = ("awaiting_post_bracket_sync",)
            s_mean: float | None = None
            s_elig = False
            s_ver = False
            s_unc = UNCERTAINTY_WITHHELD
        elif unver_wins and len(unver_wins) == len(evaluable):
            s_status = STATUS_UNVERIFIED_SOURCE
            s_reasons = ("same_source_conflicting_duplicate",)
            s_mean = None
            s_elig = False
            s_ver = False
            s_unc = UNCERTAINTY_WITHHELD
        elif not evaluable:
            s_status = STATUS_PENDING_SYNC if sync_pending else STATUS_INSUFFICIENT_CONTEXT
            s_reasons = ("awaiting_post_bracket_sync",) if sync_pending else ("insufficient_bracket_context",)
            s_mean = None
            s_elig = False
            s_ver = False
            s_unc = UNCERTAINTY_WITHHELD
        else:
            steady_frac = len(steady_wins) / len(evaluable)
            trans_frac = len(transient_wins) / len(evaluable)
            sess_hr_reasons: list[str] = []
            if s_slope is not None and abs(s_slope) > cfg.coarse_max_slope_bpm_s:
                sess_hr_reasons.append("session_slope_exceeded")
            if s_std is not None and s_std > cfg.coarse_max_spread_bpm:
                sess_hr_reasons.append("session_spread_exceeded")
            if s_half is not None and s_half > cfg.coarse_max_half_diff_bpm:
                sess_hr_reasons.append("session_half_diff_exceeded")
            if trans_frac > cfg.tier1_session_max_transient_fraction:
                sess_hr_reasons.append("transient_windows_exceeded")

            if sess_hr_reasons or steady_frac < cfg.tier1_session_min_steady_fraction or not steady_wins:
                if transient_wins or sess_hr_reasons:
                    s_status = STATUS_TRANSIENT_HR
                    s_reasons = tuple(sess_hr_reasons) if sess_hr_reasons else ("transient_hr_in_session",)
                else:
                    counts = collections.Counter(w.status for w in evaluable)
                    s_status = counts.most_common(1)[0][0]
                    s_reasons = ("insufficient_steady_window_coverage",)
                s_mean = None
                s_elig = bool(steady_wins)
                s_ver = False
                s_unc = UNCERTAINTY_WITHHELD
            else:
                s_status = STATUS_STEADY_WINDOW
                s_reasons = ()
                s_mean = math.fsum(w.label_bpm for w in steady_wins if w.label_bpm is not None) / len(steady_wins)
                s_elig = True
                s_ver = True
                s_unc = UNCERTAINTY_STEADY_WINDOW

        audit = _make_audit(counters, summaries, primary_id, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=s_status,
            reasons=s_reasons,
            session_mean_bpm=s_mean,
            window_labels_eligible=s_elig,
            steadiness_verified=s_ver,
            provisional=True,
            uncertainty=s_unc,
            selected_source=primary_id,
            source_tier=TIER_FINE_5S,
            in_session_sample_count=p_sum.in_session_count,
            empirical_median_gap_s=p_sum.empirical_median_gap_s,
            session_slope_bpm_s=s_slope,
            session_spread_bpm=s_std,
            clock_status=cstatus,
            windows=tuple(final_windows),
            audit=audit,
        )

    # Case 2: No Tier 1 stream qualified yet.
    # If sync has NOT settled yet, emit withheld_pending_sync so we never lock in a premature
    # coarse or empty label that would silently flip when Watch or Oura Cloud arrives later.
    if sync_pending:
        rs = ("awaiting_wearable_sync_settlement",)
        audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=STATUS_PENDING_SYNC,
            reasons=rs,
            session_mean_bpm=None,
            window_labels_eligible=False,
            steadiness_verified=False,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=None,
            source_tier=TIER_NONE,
            in_session_sample_count=0,
            empirical_median_gap_s=None,
            session_slope_bpm_s=None,
            session_spread_bpm=None,
            clock_status=cstatus,
            windows=_uniform_withheld_windows(specs, policy, STATUS_PENDING_SYNC, rs, cstatus),
            audit=audit,
        )

    # Select highest active verified coarse tier.
    active_verified = [sid for sid in verified_ids if summaries[sid].in_session_count > 0]
    if not active_verified:
        rs = ("no_readings_in_session",)
        audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=STATUS_INSUFFICIENT_CONTEXT,
            reasons=rs,
            session_mean_bpm=None,
            window_labels_eligible=False,
            steadiness_verified=False,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=None,
            source_tier=TIER_NONE,
            in_session_sample_count=0,
            empirical_median_gap_s=None,
            session_slope_bpm_s=None,
            session_spread_bpm=None,
            clock_status=cstatus,
            windows=_uniform_withheld_windows(specs, policy, STATUS_INSUFFICIENT_CONTEXT, rs, cstatus),
            audit=audit,
        )

    best_rank = max(TIER_RANK[summaries[sid].tier] for sid in active_verified)
    top_ids = sorted(sid for sid in active_verified if TIER_RANK[summaries[sid].tier] == best_rank)
    top_tier = summaries[top_ids[0]].tier

    # Same-tier conflict check among coarse sources.
    if len(top_ids) >= 2:
        top_means = [
            summaries[sid].session_mean_bpm
            for sid in top_ids
            if summaries[sid].session_mean_bpm is not None
        ]
        if len(top_means) >= 2 and max(top_means) - min(top_means) > cfg.same_tier_conflict_bpm:
            rs = ("same_tier_source_disagreement",)
            audit = _make_audit(counters, summaries, None, as_of_s, sync_settlement_s)
            return SessionCorrelation(
                session_start_s=session_start_s,
                session_end_s=session_end_s,
                policy=policy,
                status=STATUS_MIXED_SOURCES,
                reasons=rs,
                session_mean_bpm=None,
                window_labels_eligible=False,
                steadiness_verified=False,
                provisional=True,
                uncertainty=UNCERTAINTY_WITHHELD,
                selected_source=None,
                source_tier=top_tier,
                in_session_sample_count=sum(summaries[sid].in_session_count for sid in top_ids),
                empirical_median_gap_s=summaries[top_ids[0]].empirical_median_gap_s,
                session_slope_bpm_s=None,
                session_spread_bpm=None,
                clock_status=cstatus,
                windows=_uniform_withheld_windows(specs, policy, STATUS_MIXED_SOURCES, rs, cstatus),
                audit=audit,
            )

    chosen_id = top_ids[0]
    chosen_sum = summaries[chosen_id]
    chosen_stream = stratified[chosen_id]

    # Window-level is ALWAYS withheld_sparse_cadence for non-Tier-1 streams (0% coarse promotion!).
    win_reasons = (f"sparse_cadence_{chosen_sum.tier}",)
    sparse_windows = _uniform_withheld_windows(
        specs,
        policy,
        STATUS_SPARSE_CADENCE,
        win_reasons,
        cstatus,
        selected_source=chosen_id,
        source_tier=chosen_sum.tier,
    )

    if not allow_coarse_session:
        # Policy 3 (source_stratified_steady_bracket): fine-only, withholds coarse sessions.
        audit = _make_audit(counters, summaries, chosen_id, as_of_s, sync_settlement_s)
        return SessionCorrelation(
            session_start_s=session_start_s,
            session_end_s=session_end_s,
            policy=policy,
            status=STATUS_SPARSE_CADENCE,
            reasons=win_reasons,
            session_mean_bpm=None,
            window_labels_eligible=False,
            steadiness_verified=False,
            provisional=True,
            uncertainty=UNCERTAINTY_WITHHELD,
            selected_source=chosen_id,
            source_tier=chosen_sum.tier,
            in_session_sample_count=chosen_sum.in_session_count,
            empirical_median_gap_s=chosen_sum.empirical_median_gap_s,
            session_slope_bpm_s=None,
            session_spread_bpm=None,
            clock_status=cstatus,
            windows=sparse_windows,
            audit=audit,
        )

    # Policy 4 (stratified_tiered_correlator): evaluate coarse_session_mean_only at session level.
    s_status, s_reasons, s_mean, s_ver, s_unc, s_slope, s_std = _evaluate_coarse_session(
        chosen_id,
        chosen_stream,
        chosen_sum,
        session_start_s,
        session_end_s,
        cfg,
    )
    audit = _make_audit(counters, summaries, chosen_id, as_of_s, sync_settlement_s)
    return SessionCorrelation(
        session_start_s=session_start_s,
        session_end_s=session_end_s,
        policy=policy,
        status=s_status,
        reasons=s_reasons,
        session_mean_bpm=s_mean,
        window_labels_eligible=False,
        steadiness_verified=s_ver,
        provisional=True,
        uncertainty=s_unc,
        selected_source=chosen_id,
        source_tier=chosen_sum.tier,
        in_session_sample_count=chosen_sum.in_session_count,
        empirical_median_gap_s=chosen_sum.empirical_median_gap_s,
        session_slope_bpm_s=s_slope,
        session_spread_bpm=s_std,
        clock_status=cstatus,
        windows=sparse_windows,
        audit=audit,
    )


def correlate_session(
    session_start_s: float,
    session_end_s: float,
    samples: Iterable[HealthSample],
    *,
    windows: Sequence[Union[sg.WindowSpec, tuple[float, float]]] | None = None,
    policy: str = POLICY_STRATIFIED_TIERED,
    clock: sg.ClockState | None = sg.ClockState(),
    as_of_s: float | None = None,
    sync_settlement_s: float | None = None,
    config: MultiSourceConfig | None = None,
) -> SessionCorrelation:
    """Correlate multi-source wearable readings with a Mirror [session_start, session_end] span."""
    if policy not in POLICIES:
        raise ValueError(f"Unknown multi-source policy {policy!r}; expected one of {POLICIES}")
    if session_end_s <= session_start_s:
        raise ValueError("session_end_s must be strictly greater than session_start_s")

    cfg = config if config is not None else MultiSourceConfig()
    specs = _normalize_windows(windows, session_start_s, session_end_s, cfg.gate_config.window_s)
    effective_settlement = (
        sync_settlement_s
        if sync_settlement_s is not None
        else (session_end_s + cfg.default_sync_grace_s if as_of_s is not None else None)
    )

    stratified, summaries, counters = deduplicate_and_stratify(
        samples,
        session_start_s,
        session_end_s,
        as_of_s=as_of_s,
        config=cfg,
    )

    if policy == POLICY_NAIVE_MIXED:
        result = _correlate_naive_mixed(
            specs,
            stratified,
            summaries,
            counters,
            session_start_s,
            session_end_s,
            clock,
            as_of_s,
            effective_settlement,
            cfg,
        )
    elif policy == POLICY_UNSTRATIFIED_BRACKET:
        result = _correlate_unstratified_bracket(
            specs,
            stratified,
            summaries,
            counters,
            session_start_s,
            session_end_s,
            clock,
            as_of_s,
            effective_settlement,
            cfg,
        )
    else:
        result = _correlate_stratified(
            policy,
            specs,
            stratified,
            summaries,
            counters,
            session_start_s,
            session_end_s,
            clock,
            as_of_s,
            effective_settlement,
            cfg,
        )

    assert len(result.windows) == len(specs)
    return result


def correlate_session_trace(
    trace: Mapping[str, object],
    samples: Iterable[HealthSample],
    *,
    policy: str = POLICY_STRATIFIED_TIERED,
    clock: sg.ClockState | None = None,
    origin_s: float = 0.0,
    as_of_s: float | None = None,
    sync_settlement_s: float | None = None,
    config: MultiSourceConfig | None = None,
) -> dict[str, object]:
    """Attach delayed multi-source correlation to a schema_version=1 Mirror trace without mutating it.

    Contract guarantees:
    - Input trace is never mutated; returns a strictly finite JSON-serializable dict.
    - Zero silent row drops: output windows match input windows 1-to-1 in order.
    - Existing camera fields and live watch fields remain intact; multi-source decisions attach
      under row["multisource_wearable"] and top-level "multisource_session_correlation".
    - Default clock=None fails closed with withheld_stale_clock unless fresh clock state is supplied.
    """
    if trace.get("schema_version") != 1:
        raise ValueError(f"Unsupported trace schema_version: {trace.get('schema_version')!r}")
    in_windows = trace.get("windows")
    if not isinstance(in_windows, list) or not in_windows:
        raise ValueError("Comparison trace must contain a non-empty 'windows' list")

    cfg = config if config is not None else MultiSourceConfig()
    specs = [sg.WindowSpec(float(row["start_s"]), float(row["end_s"])) for row in in_windows]
    session_start_s = min(w.start_s for w in specs)
    session_end_s = max(w.end_s for w in specs)

    shifted: list[HealthSample] = []
    for item in samples:
        shifted.append(
            HealthSample(
                timestamp_s=item.timestamp_s - origin_s,
                bpm=item.bpm,
                source_id=item.source_id,
                store=item.store,
                device_model=item.device_model,
                cadence_hint_s=item.cadence_hint_s,
                arrival_s=(item.arrival_s - origin_s) if item.arrival_s is not None else None,
                sample_id=item.sample_id,
            )
        )

    shifted_as_of = (as_of_s - origin_s) if as_of_s is not None else None
    shifted_settlement = (sync_settlement_s - origin_s) if sync_settlement_s is not None else None

    corr = correlate_session(
        session_start_s,
        session_end_s,
        shifted,
        windows=specs,
        policy=policy,
        clock=clock,
        as_of_s=shifted_as_of,
        sync_settlement_s=shifted_settlement,
        config=cfg,
    )

    out = copy.deepcopy(dict(trace))
    out_windows = out["windows"]
    assert isinstance(out_windows, list) and len(out_windows) == len(in_windows)

    accepted_cam = [
        float(row["camera_bpm"])
        for row in out_windows
        if row.get("status") == "accepted" and row.get("camera_bpm") is not None
    ]
    cam_session_mean = (
        math.fsum(accepted_cam) / len(accepted_cam) if accepted_cam else None
    )

    for row, wdec in zip(out_windows, corr.windows):
        payload = wdec.to_dict()
        cam_bpm = row.get("camera_bpm")
        payload["camera_minus_wearable_bpm"] = (
            _round_opt(float(cam_bpm) - wdec.label_bpm)
            if cam_bpm is not None and wdec.label_bpm is not None
            else None
        )
        row["multisource_wearable"] = payload

    sess_dict = corr.to_dict()
    sess_dict.pop("windows", None)
    sess_dict["camera_session_mean_bpm"] = _round_opt(cam_session_mean)
    sess_dict["camera_minus_session_wearable_bpm"] = (
        _round_opt(cam_session_mean - corr.session_mean_bpm)
        if cam_session_mean is not None and corr.session_mean_bpm is not None
        else None
    )
    sess_dict["config"] = cfg.to_dict()
    out["multisource_session_correlation"] = sess_dict
    return out
