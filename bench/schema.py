"""Load and validate window records. The contract is documented in SCHEMA.md."""
import json
import math
import re

REQUIRED = ("person_id", "day", "start_s", "window_id", "role", "condition",
            "reference_bpm", "estimates")
OPTIONAL = ("duration_s", "subgroups", "schema")
ESTIMATE_REQUIRED = ("method", "bpm")
ESTIMATE_OPTIONAL = ("calibration_s", "reasons", "latency_s", "quality", "raw_bpm")
ROLES = ("fit", "calibration", "test")
BPM_RANGE = (20, 300)
DEFAULT_DURATION_S = 20.0
TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
SIGNED_NUMBER_TOKEN = re.compile(r"^-[0-9]{1,32}(?:\.[0-9]{1,31})?$")
# Shared by every record of one physical window, whatever the condition.
WINDOW_FIELDS = ("person_id", "day", "start_s", "role", "reference_bpm",
                 "duration_s", "subgroups")


class ValidationError(ValueError):
    """Raised with a line reference. Messages never echo field values."""


def arm_name(method, calibration_s):
    return method if not calibration_s else "%s@%gs" % (method, calibration_s)


def _number(value, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not math.isfinite(value):
        return False
    return (low is None or value >= low) and (high is None or value <= high)


def _token(value):
    return isinstance(value, str) and "\n" not in value and bool(TOKEN.match(value))


def _subgroup_value(value):
    return _token(value) or (
        isinstance(value, str) and "\n" not in value and bool(SIGNED_NUMBER_TOKEN.match(value))
    )


def _estimate(raw, where):
    if not isinstance(raw, dict):
        raise ValidationError("%s: estimate must be an object" % where)
    unknown = set(raw) - set(ESTIMATE_REQUIRED) - set(ESTIMATE_OPTIONAL)
    missing = set(ESTIMATE_REQUIRED) - set(raw)
    if unknown or missing:
        raise ValidationError("%s: estimate fields unknown %s, missing %s"
                              % (where, sorted(unknown), sorted(missing)))
    if not _token(raw["method"]) or "@" in raw["method"]:
        raise ValidationError("%s: method must be a short token" % where)
    calibration = raw.get("calibration_s", 0)
    if not _number(calibration, 0):
        raise ValidationError("%s: calibration_s must be a number >= 0" % where)
    bpm = raw["bpm"]
    if bpm is not None and not _number(bpm, *BPM_RANGE):
        raise ValidationError("%s: bpm must be null or within %d to %d" % ((where,) + BPM_RANGE))
    raw_bpm = raw.get("raw_bpm")
    if raw_bpm is not None:
        try:
            ok_raw = _number(raw_bpm, *BPM_RANGE)
        except OverflowError:
            ok_raw = False
        if not ok_raw:
            raise ValidationError("%s: raw_bpm must be null or within %d to %d" % ((where,) + BPM_RANGE))
    reasons = raw.get("reasons", [])
    if not isinstance(reasons, list) or not all(_token(r) for r in reasons):
        raise ValidationError("%s: reasons must be a list of short tokens" % where)
    if bpm is None and not reasons:
        raise ValidationError("%s: an abstention needs at least one reason" % where)
    if bpm is not None and reasons:
        raise ValidationError("%s: an estimate with a bpm cannot carry reasons" % where)
    latency = raw.get("latency_s")
    if latency is not None and not _number(latency, 0):
        raise ValidationError("%s: latency_s must be null or a number >= 0" % where)
    quality = raw.get("quality")
    if quality is not None and not _number(quality):
        raise ValidationError("%s: quality must be null or a finite number" % where)
    return dict(method=raw["method"], calibration_s=float(calibration),
                arm=arm_name(raw["method"], calibration),
                bpm=None if bpm is None else float(bpm),
                raw_bpm=None if raw_bpm is None else float(raw_bpm),
                reasons=list(reasons),
                latency_s=None if latency is None else float(latency),
                quality=None if quality is None else float(quality))


def validate_record(raw, where="record"):
    """Return one normalized record or raise ValidationError."""
    if not isinstance(raw, dict):
        raise ValidationError("%s: record must be an object" % where)
    unknown = set(raw) - set(REQUIRED) - set(OPTIONAL)
    missing = set(REQUIRED) - set(raw)
    if unknown or missing:
        # Unknown fields are refused so names, paths and signals cannot ride along.
        raise ValidationError("%s: fields unknown %s, missing %s"
                              % (where, sorted(unknown), sorted(missing)))
    for field in ("person_id", "window_id", "condition"):
        if not _token(raw[field]):
            raise ValidationError("%s: %s must be a short token" % (where, field))
    if raw["role"] not in ROLES:
        raise ValidationError("%s: role must be one of %s" % (where, ", ".join(ROLES)))
    if isinstance(raw["day"], bool) or not isinstance(raw["day"], int) or raw["day"] < 0:
        raise ValidationError("%s: day must be an integer >= 0" % where)
    if not _number(raw["start_s"], 0):
        raise ValidationError("%s: start_s must be a number >= 0" % where)
    duration = raw.get("duration_s", DEFAULT_DURATION_S)
    if not _number(duration) or duration <= 0:
        raise ValidationError("%s: duration_s must be a number > 0" % where)
    reference = raw["reference_bpm"]
    if reference is not None and not _number(reference, *BPM_RANGE):
        raise ValidationError("%s: reference_bpm must be null or within %d to %d"
                              % ((where,) + BPM_RANGE))
    subgroups = raw.get("subgroups", {})
    if not isinstance(subgroups, dict) or not all(
            _token(k) and _subgroup_value(v) for k, v in subgroups.items()):
        raise ValidationError("%s: subgroups must map short tokens to short tokens" % where)
    if "schema" in raw and raw["schema"] != "mirrxor-bench/1":
        raise ValidationError("%s: unsupported schema" % where)
    if not isinstance(raw["estimates"], list):
        raise ValidationError("%s: estimates must be a list" % where)
    estimates = {}
    for raw_estimate in raw["estimates"]:
        estimate = _estimate(raw_estimate, where)
        if estimate["arm"] in estimates:
            raise ValidationError("%s: duplicate method and calibration_s" % where)
        estimates[estimate["arm"]] = estimate
    return dict(person_id=raw["person_id"], day=raw["day"], start_s=float(raw["start_s"]),
                window_id=raw["window_id"], role=raw["role"], condition=raw["condition"],
                reference_bpm=None if reference is None else float(reference),
                duration_s=float(duration), subgroups=dict(subgroups), estimates=estimates)


def validate_records(raws):
    """Validate an iterable of raw records, including cross-record consistency."""
    records, windows, seen = [], {}, {}
    for number, raw in enumerate(raws, 1):
        where = "record %d" % number
        record = validate_record(raw, where)
        key = (record["window_id"], record["condition"])
        if key in seen:
            raise ValidationError("%s: repeats the window and condition of record %d"
                                  % (where, seen[key]))
        seen[key] = number
        shared = tuple(record[f] for f in WINDOW_FIELDS)
        first = windows.setdefault(record["window_id"], (number, shared))
        if first[1] != shared:
            raise ValidationError(
                "%s: disagrees with record %d about a window shared across conditions"
                % (where, first[0]))
        records.append(record)
    if not records:
        raise ValidationError("no records")
    return records


def load(path):
    """Read JSON Lines. Blank lines are skipped."""
    raws = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                raws.append(json.loads(line, parse_constant=_reject_constant))
            except ValueError:
                raise ValidationError("line %d: invalid JSON" % number) from None
    return validate_records(raws)


def _reject_constant(name):
    raise ValueError(name)
