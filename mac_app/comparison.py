"""Allowlisted, relative-time snapshots of a consented comparison session."""
import json
import math
from .atomic_export import new_export

from .session import MAX_LAG, TYPED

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


def snapshot(session, *, research=False, public=False):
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
    return json.dumps(dict(schema_version=1, decoder="Experimental POS" if public else "MirrXor v0.4",
                           purpose="research handback" if research else "local only",
                           camera_category=session.camera_category, max_lag_s=MAX_LAG,
                           windows=rows, **extra), allow_nan=False, indent=2) + "\n"


def save_new(filename, preview):
    with new_export(filename) as out:
        if out.write(preview) != len(preview):
            raise OSError("Incomplete trace")
