"""Allowlisted, relative-time snapshots of a consented comparison session."""
from collections.abc import Mapping
import json
import math
from .atomic_export import new_export
from .lag_align_v3 import (
    MAC_REF_SOURCES,
    TraceAlignmentSummary,
    align_windows_v3,
    normalize_mac_ref_source,
)
from .session import ALLOWED_DISTORTING_EFFECTS, MAX_LAG, TYPED

CAMERAS = ("Mac webcam", "iPhone Continuity Camera", "Other / unknown")
REASONS = set("""
    short low_fps face gap color_jump awb_step flat outside_band stale_chroma edge temporal_noise
    spatial_correlation unstable pos_disagreement weak_consensus weak_peak competing_peak
    non_finite_input non_finite_score
""".split())


def number(value, limit):
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > limit:
        raise ValueError("Invalid trace value")
    return round(value, 6)


def _extract_ref_series(ref_samples, *, origin, relative):
    ref_times = []
    ref_bpms = []
    for sample in ref_samples:
        t_raw, b_raw = sample
        if isinstance(t_raw, bool) or isinstance(b_raw, bool):
            ref_times.append(t_raw)
            ref_bpms.append(b_raw)
            continue
        t_val = float(t_raw)
        if not relative:
            t_val -= origin
        ref_times.append(t_val)
        ref_bpms.append(float(b_raw))
    return ref_times, ref_bpms


def align_trace_v3(
    session_or_trace,
    *,
    ref_source=None,
    ref_samples=None,
    ref_times_relative=False,
    now_s=None,
    tau_bench_cal=None,
) -> TraceAlignmentSummary:
    """Align a Mac Session or parsed Trace JSON dict using lag-alignment v3.

    Defaults ``ref_source`` fail-closed to ``unknown_legacy`` whenever omitted
    or coming from unverified legacy CSV / Relay / Shortcut / BLE traces.
    Strictly excludes ``Early`` (10-19 s) and disturbance-masked provisional
    windows as well as manual typed readings.
    """
    if isinstance(session_or_trace, Mapping):
        raw_windows = session_or_trace.get("windows", ())
        eff_source = (
            ref_source if ref_source is not None else session_or_trace.get("ref_source")
        )
        if ref_samples is not None:
            ref_times, ref_bpms = _extract_ref_series(ref_samples, origin=0.0, relative=True)
        else:
            ref_times = []
            ref_bpms = []
            for row in raw_windows:
                if not isinstance(row, Mapping):
                    continue
                watch = row.get("watch")
                if not isinstance(watch, Mapping) or watch.get("source") == "typed":
                    continue
                if "observed_s" in watch and "bpm" in watch:
                    ref_times.append(watch["observed_s"])
                    ref_bpms.append(watch["bpm"])
        return align_windows_v3(
            raw_windows,
            ref_times,
            ref_bpms,
            ref_source=eff_source,
            now_s=now_s,
            tau_bench_cal=tau_bench_cal,
        )

    eff_source = (
        ref_source if ref_source is not None else getattr(session_or_trace, "ref_source", None)
    )
    windows = getattr(session_or_trace, "windows", ())
    if not windows:
        return align_windows_v3(
            (),
            (),
            (),
            ref_source=eff_source,
            now_s=now_s,
            tau_bench_cal=tau_bench_cal,
        )

    origin = windows[0].start
    norm_windows = []
    extracted_times = []
    extracted_bpms = []
    for w in windows:
        row = {
            "start_s": w.start - origin,
            "end_s": w.end - origin,
            "window_seconds": (
                int(w.window_seconds) if w.window_seconds is not None else (w.end - w.start)
            ),
            "status": "accepted" if w.camera is not None else "withheld",
            "early": bool(w.early),
            "masked": bool(w.masked),
            "provisional": bool(w.is_early_or_masked),
            "camera_bpm": w.camera,
            "green_ac_10hz": (w.signal if w.signal and len(w.signal) == 200 else None),
            "identity_epoch": w.identity_epoch,
        }
        norm_windows.append(row)
        if ref_samples is None and w.watch is not None and not w.typed and w.observed is not None:
            extracted_times.append(w.observed - origin)
            extracted_bpms.append(w.watch)

    if ref_samples is not None:
        ref_times, ref_bpms = _extract_ref_series(
            ref_samples, origin=origin, relative=bool(ref_times_relative)
        )
    else:
        ref_times, ref_bpms = extracted_times, extracted_bpms

    now_rel = now_s
    if (
        now_s is not None
        and not ref_times_relative
        and isinstance(now_s, (int, float))
        and not isinstance(now_s, bool)
    ):
        now_rel = float(now_s) - origin

    return align_windows_v3(
        norm_windows,
        ref_times,
        ref_bpms,
        ref_source=eff_source,
        now_s=now_rel,
        tau_bench_cal=tau_bench_cal,
    )


def snapshot(
    session,
    *,
    research=False,
    public=False,
    ref_source=None,
    ref_samples=None,
    ref_times_relative=False,
    include_lag_alignment=False,
    now_s=None,
    tau_bench_cal=None,
):
    if session.camera_category not in CAMERAS or not session.windows:
        raise ValueError("No opted-in windows")
    origin = session.windows[0].start
    rows = []
    for w in session.windows:
        reasons = [r if r in REASONS else "other" for r in w.status.split("+")]
        row = dict(start_s=number(w.start-origin, 86400*365),
                   end_s=number(w.end-origin, 86400*365),
                   window_seconds=(int(w.window_seconds) if w.window_seconds is not None
                                   else number(w.end-w.start, 86400*365)),
                   status="accepted" if w.camera is not None else "withheld",
                   reasons=[] if w.camera is not None else reasons,
                   early=bool(w.early),
                   masked=bool(w.masked),
                   provisional=bool(w.is_early_or_masked),
                   quality=None if w.quality is None else number(w.quality, 1),
                   camera_bpm=None if w.camera is None else number(w.camera, 300),
                   watch=None)
        if w.identity_epoch is not None:
            row["identity_epoch"] = int(w.identity_epoch)
        if w.active_distorting_effects:
            effects_out = [
                e for e in w.active_distorting_effects
                if isinstance(e, str) and e in ALLOWED_DISTORTING_EFFECTS
            ]
            if effects_out:
                row["active_distorting_effects"] = effects_out
        if session.include_signal:
            row["green_ac_10hz"] = ([number(x, 255) for x in w.signal]
                                    if w.signal and len(w.signal) == 200 else None)
        if w.watch is not None:
            source = {"Relay": "relay", "CSV": "csv", TYPED: "typed"}[w.source]
            age = None if w.typed or w.received is None else number(w.received-w.observed, 86400*365)
            row["watch"] = dict(bpm=number(w.watch, 300), source=source,
                                observed_s=number(w.observed-origin, 86400*365),
                                end_minus_observed_s=number(w.end-w.observed, MAX_LAG),
                                age_at_receipt_s=age, provisional=True,
                                uncertainty="typing time, possible repeat" if w.typed
                                else "unknown Watch clock offset and measurement interval")
        rows.append(row)
    extra = {}
    if session.capture_summary is not None:
        summary = session.capture_summary.to_dict()
        extra["capture"] = dict(
            start_s=number(session.capture_start - origin, 86400*365),
            end_s=number(session.capture_end - origin, 86400*365),
            **{key: value for key, value in summary.items()
               if key.endswith(("_seconds", "_cause_counts"))})
    eff_source = ref_source if ref_source is not None else getattr(session, "ref_source", None)
    if include_lag_alignment or eff_source is not None or ref_samples is not None:
        align_summary = align_trace_v3(
            session,
            ref_source=eff_source,
            ref_samples=ref_samples,
            ref_times_relative=ref_times_relative,
            now_s=now_s,
            tau_bench_cal=tau_bench_cal,
        )
        extra["lag_alignment_v3"] = align_summary.to_dict()
    return json.dumps(dict(schema_version=1, decoder="Experimental POS" if public else "MirrXor v0.4",
                           purpose="research handback" if research else "local only",
                           camera_category=session.camera_category, max_lag_s=MAX_LAG,
                           windows=rows, **extra), allow_nan=False, indent=2) + "\n"


def save_new(filename, preview):
    with new_export(filename) as out:
        if out.write(preview) != len(preview):
            raise OSError("Incomplete trace")
