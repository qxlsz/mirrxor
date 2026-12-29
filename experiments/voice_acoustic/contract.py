"""What may leave the extractor.

A payload is bytes that match a finite grammar: fixed names, a closed list of tasks and reasons,
and numbers written in one way on a fixed grid. There is no rule that accepts free text, so words,
samples and contours have nowhere to go. Numbers can still hide a message on purpose, so the
grammar also bounds how much one payload can carry (`capacity_bits`).
"""
from itertools import combinations
import json
import math
import re

SCHEMA = "mirrxor-voice-acoustic/1"
# name: low, high, step, decimals. Steps are coarse on purpose.
BREATH = {
    "unvoiced_fraction": (0, 1, 0.05, 2),
    "pause_count": (0, 150, 1, 0),
    "pause_median_s": (0.3, 20.0, 0.1, 1),
    "slow_cycles_per_min": (4, 40, 0.5, 1),
    "slow_regularity": (0, 1, 0.1, 1),
}
VOICE = {
    "voiced_fraction": (0, 1, 0.05, 2),
    "pitch_median_hz": (60, 500, 10, 0),
    "pitch_spread_st": (0, 24, 1, 0),
    "fast_cycles_hz": (1, 12, 0.5, 1),
}
# Measured and tested, never exported. README.md gives the reason for each.
WITHHELD = ("fast_depth", "jitter_pct", "shimmer_pct", "hnr_db", "tilt_db_per_octave", "f1_hz", "f2_hz")
TASKS = {"quiet_breathing": BREATH, "sustained_vowel": {**BREATH, **VOICE}, "speech": {**BREATH, **VOICE}}
REJECTED = ("window_length", "clipped", "silence", "voice_present")      # every descriptor is null
PARTIAL = ("no_voicing", "no_slow_cycle", "no_fast_cycle", "out_of_range")
CODES = ("not_bytes", "not_in_grammar", "nulls_do_not_match_reasons")


class ContractError(ValueError):
    """Carries one of CODES. Refused content is never repeated."""

    def __init__(self, code):
        assert code in CODES
        super().__init__(code)


def _tokens(low, high, step, decimals):
    return ["%.*f" % (decimals, low + k * step) for k in range(int(round((high - low) / step)) + 1)]


def _reasons():
    subsets = [(r,) for r in REJECTED] + [c for n in range(len(PARTIAL) + 1) for c in combinations(PARTIAL, n)]
    return [json.dumps(list(s), separators=(",", ":")) for s in subsets]


def _render(task, values, reasons):
    fields = ",".join('"%s":%s' % (name, values[name]) for name in TASKS[task])
    return ('{"schema":"%s","source":"synthetic","task":"%s","window_s":60,"descriptors":{%s},"reasons":%s}'
            % (SCHEMA, task, fields, reasons))


def _grammar():
    def any_of(options):
        return "(?:%s)" % "|".join(map(re.escape, options))
    forms = []
    for task, fields in TASKS.items():
        # Escape the frame around the holes, then fill the holes with the allowed tokens.
        frame = re.escape(_render(task, {name: "<%s>" % name for name in fields}, "<reasons>"))
        for name, spec in fields.items():
            frame = frame.replace(re.escape("<%s>" % name), any_of(["null"] + _tokens(*spec)))
        forms.append(frame.replace(re.escape("<reasons>"), any_of(_reasons())))
    return re.compile("|".join("(?:%s)" % f for f in forms), re.ASCII)


GRAMMAR = _grammar()
MAX_BYTES = max(len(_render(t, {n: max(["null"] + _tokens(*s), key=len) for n, s in f.items()},
                            max(_reasons(), key=len))) for t, f in TASKS.items())


def capacity_bits(task):
    """Upper bound on what one payload of this task can carry, from counting valid payloads."""
    count = len(_reasons())
    for spec in TASKS[task].values():
        count *= len(_tokens(*spec)) + 1
    return math.log2(count)


def check(data):
    """Return the parsed payload, or raise ContractError. Works on bytes, not on a parsed object.

    Parsing first would hide text in repeated keys, escapes, spacing and number formats.
    """
    if type(data) is not bytes:
        raise ContractError("not_bytes")
    text = data.decode("ascii", "replace") if len(data) <= MAX_BYTES else ""
    if not GRAMMAR.fullmatch(text):
        raise ContractError("not_in_grammar")
    payload = json.loads(text)
    values, reasons = payload["descriptors"], payload["reasons"]
    nulls = {name for name, value in values.items() if value is None}
    if values["pause_count"] == 0:
        if values["pause_median_s"] is not None:
            raise ContractError("nulls_do_not_match_reasons")
        nulls.remove("pause_median_s")          # no pause has no length, which needs no reason
    if nulls != set(values) if set(reasons) & set(REJECTED) else bool(nulls) != bool(reasons):
        raise ContractError("nulls_do_not_match_reasons")
    return payload


def export(described, task):
    """Round raw descriptors onto the grid and return payload bytes that passed `check`."""
    raw, reasons = described
    values, reasons = {}, list(reasons)
    for name, (low, high, step, decimals) in TASKS[task].items():
        value, values[name] = raw.get(name), "null"
        if value is None:
            continue
        index = math.floor((value - low) / step + 0.5) if math.isfinite(value) else -1
        if 0 <= index <= round((high - low) / step):
            values[name] = "%.*f" % (decimals, low + index * step)
        elif "out_of_range" not in reasons:
            reasons.append("out_of_range")
    data = _render(task, values, json.dumps(reasons, separators=(",", ":"))).encode("ascii")
    check(data)
    return data
