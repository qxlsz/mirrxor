"""What may leave the extractor.

A payload is bytes that match a finite grammar: fixed names, a closed list of tasks and reasons,
and numbers written in one way on a fixed grid. There is no rule that accepts free text, so words,
samples and contours have nowhere to go. Numbers can still hide a message on purpose, so the
grammar also bounds how much one payload can carry (`capacity_bits`), and `WindowGate` caps
emission to at most one payload per non-overlapping 60 s window.
"""
from itertools import combinations
import json
import math
import re

SCHEMA = "mirrxor-voice-acoustic/1"
WINDOW_S = 60
PAUSE_MIN_CS = 30       # 0.3 s minimum pause length, in centiseconds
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
CLEARED = ("quiet_breathing",)
REJECTED = ("window_length", "clipped", "silence", "voice_present")      # every descriptor is null
PARTIAL = ("no_voicing", "no_slow_cycle", "no_fast_cycle", "out_of_range")
REJECTED_BY_TASK = {
    "quiet_breathing": REJECTED,
    "sustained_vowel": REJECTED[:3],
    "speech": REJECTED[:3],
}
PARTIAL_BY_TASK = {
    "quiet_breathing": ("no_slow_cycle", "out_of_range"),
    "sustained_vowel": PARTIAL,
    "speech": PARTIAL,
}
REASON_FIELDS = {
    "no_voicing": frozenset(("pitch_median_hz", "pitch_spread_st")),
    "no_slow_cycle": frozenset(("slow_cycles_per_min", "slow_regularity")),
    "no_fast_cycle": frozenset(("fast_cycles_hz",)),
}
CODES = (
    "not_bytes",
    "not_in_grammar",
    "unknown_task",
    "task_not_allowed",
    "nulls_do_not_match_reasons",
    "impossible_window",
    "rate_limited",
)


class ContractError(ValueError):
    """Carries one of CODES. Refused content is never repeated."""

    def __init__(self, code):
        assert code in CODES
        super().__init__(code)


def _allowed_tasks(allowed):
    if isinstance(allowed, (str, bytes)):
        raise ContractError("unknown_task")
    try:
        tasks = frozenset(allowed)
    except TypeError:
        raise ContractError("unknown_task") from None
    if any(type(task) is not str or task not in TASKS for task in tasks):
        raise ContractError("unknown_task")
    return tasks


def _finite_number(value):
    if type(value) not in (int, float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _tokens(low, high, step, decimals):
    return ["%.*f" % (decimals, low + k * step) for k in range(int(round((high - low) / step)) + 1)]


def _reasons(task=None):
    rejected = REJECTED if task is None else REJECTED_BY_TASK[task]
    partial = PARTIAL if task is None else PARTIAL_BY_TASK[task]
    subsets = [(r,) for r in rejected] + [c for n in range(len(partial) + 1) for c in combinations(partial, n)]
    return [json.dumps(list(s), separators=(",", ":")) for s in subsets]


def _render(task, values, reasons):
    fields = ",".join('"%s":%s' % (name, values[name]) for name in TASKS[task])
    return ('{"schema":"%s","source":"synthetic","task":"%s","window_s":%d,"descriptors":{%s},"reasons":%s}'
            % (SCHEMA, task, WINDOW_S, fields, reasons))


def _grammar():
    def any_of(options):
        return "(?:%s)" % "|".join(map(re.escape, options))
    forms = []
    for task, fields in TASKS.items():
        # Escape the frame around the holes, then fill the holes with the allowed tokens.
        frame = re.escape(_render(task, {name: "<%s>" % name for name in fields}, "<reasons>"))
        for name, spec in fields.items():
            frame = frame.replace(re.escape("<%s>" % name), any_of(["null"] + _tokens(*spec)))
        forms.append(frame.replace(re.escape("<reasons>"), any_of(_reasons(task))))
    return re.compile("|".join("(?:%s)" % f for f in forms), re.ASCII)


GRAMMAR = _grammar()
MAX_BYTES = max(len(_render(t, {n: max(["null"] + _tokens(*s), key=len) for n, s in f.items()},
                            max(_reasons(t), key=len))) for t, f in TASKS.items())


def capacity_bits(task):
    """Upper bound on what one payload of this task can carry, from counting valid payloads."""
    if type(task) is not str or task not in TASKS:
        raise ContractError("unknown_task")
    count = len(_reasons(task))
    for spec in TASKS[task].values():
        count *= len(_tokens(*spec)) + 1
    return math.log2(count)


def _check_window(values):
    """Reject descriptor combinations that cannot describe one WINDOW_S (60 s) window."""
    window_cs = WINDOW_S * 100
    uf = values["unvoiced_fraction"]
    vf = values.get("voiced_fraction")
    uf_pct = None if uf is None else int(round(uf * 100))
    vf_pct = None if vf is None else int(round(vf * 100))
    if uf_pct is not None and vf_pct is not None and uf_pct + vf_pct > 100:
        raise ContractError("impossible_window")
    pauses, median_s = values["pause_count"], values["pause_median_s"]
    if pauses is not None and pauses > 0 and median_s is not None:
        median_cs = int(round(median_s * 100))
        min_pause_cs = ((pauses - 1) // 2) * PAUSE_MIN_CS + (pauses // 2 + 1) * max(PAUSE_MIN_CS, median_cs - 5)
        if min_pause_cs > window_cs:
            raise ContractError("impossible_window")
        n_sound = (uf_pct is not None) + (vf_pct is not None)
        if n_sound:
            sound_pct = (uf_pct or 0) + (vf_pct or 0)
            min_sound_cs = max(0, sound_pct * WINDOW_S - 150 * n_sound - 8 * pauses)
            if min_sound_cs + min_pause_cs > window_cs:
                raise ContractError("impossible_window")


def check(data, allowed=CLEARED):
    """Return the parsed payload, or raise ContractError. Works on bytes, not on a parsed object.

    Parsing first would hide text in repeated keys, escapes, spacing and number formats.
    Only cleared profiles (`CLEARED`) are accepted unless `allowed` explicitly opts into others.
    """
    if type(data) is not bytes:
        raise ContractError("not_bytes")
    allowed_tasks = _allowed_tasks(allowed)
    text = data.decode("ascii", "replace") if len(data) <= MAX_BYTES else ""
    if not GRAMMAR.fullmatch(text):
        raise ContractError("not_in_grammar")
    payload = json.loads(text)
    task = payload["task"]
    if task not in allowed_tasks:
        raise ContractError("task_not_allowed")
    values, reasons = payload["descriptors"], payload["reasons"]
    nulls = {name for name, value in values.items() if value is None}
    if values["pause_count"] == 0:
        if values["pause_median_s"] is not None:
            raise ContractError("nulls_do_not_match_reasons")
        nulls.remove("pause_median_s")          # no pause has no length, which needs no reason
    if set(reasons) & set(REJECTED_BY_TASK[task]):
        if nulls != set(values):
            raise ContractError("nulls_do_not_match_reasons")
        return payload
    explained = set()
    for reason in reasons:
        if reason in REASON_FIELDS:
            fields = REASON_FIELDS[reason]
            if not fields <= nulls:
                raise ContractError("nulls_do_not_match_reasons")
            explained |= fields
    if ("out_of_range" in reasons) != bool(nulls - explained):
        raise ContractError("nulls_do_not_match_reasons")
    _check_window(values)
    return payload


class WindowGate:
    """Enforce at most one accepted payload per non-overlapping `min_interval_s` (default 60 s)."""

    def __init__(self, allowed=CLEARED, min_interval_s=WINDOW_S):
        self._allowed = _allowed_tasks(allowed)
        interval = _finite_number(min_interval_s)
        if interval is None or interval < WINDOW_S:
            raise ContractError("rate_limited")
        self._min_interval_s = interval
        self._last_s = None

    def check(self, data, now_s):
        """Validate `data` and reject payloads emitted faster than one per `min_interval_s`."""
        now = _finite_number(now_s)
        if now is None:
            raise ContractError("rate_limited")
        payload = check(data, allowed=self._allowed)
        if self._last_s is not None and (now - self._last_s) < self._min_interval_s:
            raise ContractError("rate_limited")
        self._last_s = now
        return payload


def export(described, task, allowed=CLEARED):
    """Round raw descriptors onto the grid and return payload bytes that passed `check`."""
    allowed_tasks = _allowed_tasks(allowed)
    if type(task) is not str or task not in TASKS:
        raise ContractError("unknown_task")
    if task not in allowed_tasks:
        raise ContractError("task_not_allowed")
    raw, reasons = described
    if isinstance(reasons, (str, bytes)) or not isinstance(reasons, (list, tuple)):
        raise ContractError("not_in_grammar")
    reasons = list(reasons)
    if any(type(reason) is not str for reason in reasons):
        raise ContractError("not_in_grammar")
    values = {}
    for name, (low, high, step, decimals) in TASKS[task].items():
        value, values[name] = raw.get(name), "null"
        if value is None:
            continue
        if type(value) not in (int, float, bool):
            raise TypeError("descriptor value must be numeric")
        if low - step <= value <= high + step:
            index = math.floor((value - low) / step + 0.5)
        else:
            index = -1
        if 0 <= index <= round((high - low) / step):
            values[name] = "%.*f" % (decimals, low + index * step)
        elif "out_of_range" not in reasons:
            reasons.append("out_of_range")
    data = _render(task, values, json.dumps(reasons, separators=(",", ":"))).encode("ascii")
    check(data, allowed=allowed_tasks)
    return data
