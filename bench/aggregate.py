"""Map the published aggregate files onto the bench dimensions.

Reads results.json (Mirror v0.1) and results-v02.json (MirrXor v0.2). Each
dimension states whether the published numbers support it and why. Nothing
is recomputed from recordings and per-person vectors are never copied.
"""
import json

from . import SCHEMA
from .schema import ValidationError
from .score import rounded

ABSENT = dict(valid=False, note="Not measured by this release.", data=None)
# People counts for v0.1 come from the model card (README.md), not the JSON.
V01_HELD_OUT_PEOPLE = 2
V01_CONDITIONS = {"original": "held_out", "crf28": "crf28", "crf43": "crf43"}


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _pair(first, second):
    return dict(shared_windows=first["n"], baseline_mae=first["mae"], arm_mae=second["mae"],
                delta_mae=None if not first["n"] else second["mae"] - first["mae"],
                baseline_over_10=first["over_10"], arm_over_10=second["over_10"])


def v01(raw):
    """Fitted spectral model against POS. Both share one acceptance gate."""
    coverage, shared, unmatched = {}, {}, {}
    for name, key in V01_CONDITIONS.items():
        entry = raw[key]
        coverage[name] = dict(scheduled=entry["total"], accepted=entry["accepted"],
                              coverage=entry["coverage"], reasons=entry["flags"])
        pos, fitted = entry["pos"], entry["fitted"]
        if (pos is None) != (entry["accepted"] == 0) or (pos is None) != (fitted is None):
            raise ValidationError("v0.1 aggregate is inconsistent about accepted windows")
        shared[name] = dict(
            shared_windows=entry["accepted"],
            baseline_mae=pos and pos["mae"], arm_mae=fitted and fitted["mae"],
            baseline_rmse=pos and pos["rmse"], arm_rmse=fitted and fitted["rmse"],
            delta_mae=None if pos is None else fitted["mae"] - pos["mae"])
        unmatched[name] = dict(baseline_mae=pos and pos["mae"], arm_mae=fitted and fitted["mae"],
                               coverage=entry["coverage"])
    return dict(
        release="Mirror v0.1", baseline="pos", arm="fitted",
        dimensions=dict(
            shared_windows=dict(
                valid=True, data=shared,
                note="One gate decides acceptance for both methods, so both errors use "
                     "the same accepted windows."),
            held_out_people=dict(
                valid=True, data=dict(people=V01_HELD_OUT_PEOPLE, original=shared["original"]),
                note="Two held-out people per the model card, eight windows each. Fitting "
                     "used windows from a single other person. No interval is available."),
            compression=dict(
                valid=False, data=unmatched,
                note="Accepted windows are not identified per condition, so differences "
                     "between conditions are unmatched and no change is reported. The CRF 43 "
                     "bitrate gate was added after seeing these windows. Treat that row as "
                     "a regression check."),
            coverage=dict(valid=True, data=coverage,
                          note="Shared gate, identical coverage for both methods."),
            future_days=ABSENT, calibration_duration=ABSENT, subgroup_error=ABSENT,
            latency=ABSENT))


def v02(raw):
    """Pretrained RhythmFormer against POS on four held-out people."""
    methods = ("pos", "rhythmformer")
    conditions = raw["conditions"]
    coverage = {c: {m: dict(scheduled=e[m]["n"] + e[m]["abstentions"], accepted=e[m]["n"],
                            coverage=e[m]["coverage"], reasons=e[m]["reasons"],
                            mae=e[m]["mae"], bias=e[m]["bias"], over_10=e[m]["over_10"])
                    for m in methods} for c, e in conditions.items()}
    shared = {c: _pair(e["pos_to_rhythmformer"]["first"], e["pos_to_rhythmformer"]["second"])
              for c, e in conditions.items()}
    changes = {}
    for key, entry in raw["changes"].items():
        method, _, condition = key.partition("_original_to_")
        changes.setdefault(condition, {})[method] = dict(
            matched_windows=entry["first"]["n"], original_mae=entry["first"]["mae"],
            condition_mae=entry["second"]["mae"], delta_mae=entry["delta_mae"])
    joint = {}
    for condition, entry in raw["both_methods_matched_changes"].items():
        deltas = {m: entry[m]["delta_mae"] for m in methods}
        joint[condition] = dict(
            jointly_matched_windows=entry["pos"]["first"]["n"],
            baseline_delta_mae=deltas["pos"], arm_delta_mae=deltas["rhythmformer"],
            difference=None if deltas["pos"] is None else deltas["rhythmformer"] - deltas["pos"])
    if "original" not in shared:
        raise ValidationError("v0.2 aggregate lacks the original condition")
    return dict(
        release="MirrXor v0.2", baseline="pos", arm="rhythmformer",
        dimensions=dict(
            shared_windows=dict(
                valid=True, data=shared,
                note="Published intersection of windows accepted by both methods."),
            held_out_people=dict(
                valid=True,
                data=dict(people=raw["participants"],
                          windows_per_person=raw["windows_per_participant"],
                          original=shared["original"]),
                note="No fitting on this dataset. One window per person, so window and "
                     "person counts coincide and no interval is available."),
            compression=dict(
                valid=True, data=dict(per_method=changes, jointly_matched=joint),
                note="Changes use windows a method accepted in both encodes. The joint "
                     "rows hold both methods to one set of windows."),
            coverage=dict(valid=True, data=coverage,
                          note="Errors cover accepted windows only."),
            latency=dict(
                valid=False,
                data={c: dict(mean_pipeline_seconds=e["mean_inference_seconds"])
                      for c, e in conditions.items()},
                note="One timer spans both pipelines, includes early rejection and differs "
                     "by container. It cannot be split by method."),
            future_days=ABSENT, calibration_duration=ABSENT, subgroup_error=ABSENT))


def report(v01_path=None, v02_path=None):
    sources = {}
    for name, path, adapter in (("v01", v01_path, v01), ("v02", v02_path, v02)):
        if path is None:
            continue
        try:
            sources[name] = adapter(_load(path))
        except (KeyError, TypeError, AttributeError):
            raise ValidationError("%s aggregate does not have the expected layout" % name) from None
    if not sources:
        raise ValidationError("no aggregate files supplied")
    return rounded(dict(schema=SCHEMA, kind="public_aggregates", sources=sources))
