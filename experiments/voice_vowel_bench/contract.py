"""Non-reconstructible scalar-summary acoustic contract for sustained vowel /a:/.

Every payload is ASCII bytes matching an exact finite grammar: fixed field names,
closed task and rejection reason vocabularies, and 6 window-level summary scalars
quantized onto coarse canonical grids. Raw waveforms, temporal frame sequences,
MFCCs, mel-spectrograms, formant tracks, embeddings, and transcripts have no
representation in this grammar.

Fail-closed policy:
- Accepted payloads (`reasons: []`) MUST carry all 6 non-null scalars on grid.
- Rejected payloads (`reasons: [<reason>]`) MUST carry all 6 descriptors as `null`.
- `capacity_bits` bounds per-payload information strictly (36.22 bits/payload).
- `WindowGate` enforces at most one accepted payload per cooldown interval (default 60 s).
"""
from __future__ import annotations

import json
import math
import re

SCHEMA = "mirrxor-voice-vowel/1"
SOURCE = "synthetic"
WINDOW_S = 4
MIN_COOLDOWN_S = 60

# descriptor_name: (low, high, step, decimals)
DESCRIPTORS = {
    "f0_median_hz": (70, 350, 2, 0),
    "cpps_db": (2.0, 26.0, 0.5, 1),
    "hnr_db": (0.0, 30.0, 0.5, 1),
    "jitter_local_pct": (0.0, 5.0, 0.1, 1),
    "shimmer_local_pct": (0.0, 15.0, 0.2, 1),
    "spectral_tilt_db_oct": (-24.0, 0.0, 0.5, 1),
}

TASKS = {"sustained_vowel_a": DESCRIPTORS}
CLEARED = ("sustained_vowel_a",)

REJECTED = (
    "window_length",
    "clipped",
    "silence",
    "no_voicing",
    "non_stationary",
    "pitch_unstable",
    "not_vowel_spectrum",
    "low_snr_or_reverb",
    "out_of_range",
)

CODES = (
    "not_bytes",
    "not_in_grammar",
    "unknown_task",
    "task_not_allowed",
    "nulls_do_not_match_reasons",
    "rate_limited",
)


class ContractError(ValueError):
    """Fixed-code contract error. Rejected input is never echoed."""

    def __init__(self, code: str):
        assert code in CODES
        super().__init__(code)
        self.code = code


def _allowed_tasks(allowed) -> frozenset:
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


def _format_grid_value(value: float, decimals: int) -> str:
    if abs(value) < 1e-12:
        value = 0.0
    return "%.*f" % (decimals, value)


def _tokens(low: float, high: float, step: float, decimals: int) -> list:
    steps = int(round((high - low) / step))
    return [_format_grid_value(low + k * step, decimals) for k in range(steps + 1)]


def _reason_tokens() -> list:
    options = [[]] + [[r] for r in REJECTED]
    return [json.dumps(item, separators=(",", ":")) for item in options]


def _render(task: str, values: dict, reasons_json: str) -> str:
    fields = ",".join('"%s":%s' % (name, values[name]) for name in TASKS[task])
    return (
        '{"schema":"%s","source":"%s","task":"%s","window_s":%d,'
        '"descriptors":{%s},"reasons":%s}'
        % (SCHEMA, SOURCE, task, WINDOW_S, fields, reasons_json)
    )


def _compile_grammar() -> re.Pattern:
    def any_of(options: list) -> str:
        return "(?:%s)" % "|".join(map(re.escape, options))

    forms = []
    for task, fields in TASKS.items():
        # Accepted form: all 6 descriptors non-null, reasons == []
        acc_frame = re.escape(_render(task, {n: "<%s>" % n for n in fields}, "[]"))
        for name, spec in fields.items():
            acc_frame = acc_frame.replace(re.escape("<%s>" % name), any_of(_tokens(*spec)))
        forms.append(acc_frame)

        # Rejected form: all 6 descriptors null, single reason from REJECTED
        rej_frame = re.escape(_render(task, {n: "null" for n in fields}, "<reasons>"))
        rej_reasons = [json.dumps([r], separators=(",", ":")) for r in REJECTED]
        forms.append(rej_frame.replace(re.escape("<reasons>"), any_of(rej_reasons)))

    return re.compile("|".join("(?:%s)" % f for f in forms), re.ASCII)


GRAMMAR = _compile_grammar()
MAX_BYTES = max(
    len(
        _render(
            task,
            {n: max(["null"] + _tokens(*spec), key=len) for n, spec in fields.items()},
            max(_reason_tokens(), key=len),
        )
    )
    for task, fields in TASKS.items()
)


def exact_valid_payload_count(task: str = "sustained_vowel_a") -> int:
    """Exact number of distinct valid payloads accepted by the grammar for `task`."""
    if type(task) is not str or task not in TASKS:
        raise ContractError("unknown_task")
    accepted = 1
    for spec in TASKS[task].values():
        accepted *= len(_tokens(*spec))
    rejected = len(REJECTED)
    return accepted + rejected


def capacity_bits(task: str = "sustained_vowel_a") -> float:
    """Exact per-payload information ceiling (log2 of valid payload count)."""
    return math.log2(exact_valid_payload_count(task))


def check(data: bytes, allowed=CLEARED) -> dict:
    """Validate raw ASCII payload bytes against the finite grammar.

    Never parses untrusted JSON before grammar matching, blocking duplicate keys,
    escapes, whitespace smuggling, float-encoded text, and extra fields.
    """
    if type(data) is not bytes:
        raise ContractError("not_bytes")
    allowed_tasks = _allowed_tasks(allowed)
    text = data.decode("ascii", "replace") if len(data) <= MAX_BYTES else ""
    if not GRAMMAR.fullmatch(text):
        # Provide specific task_not_allowed only when task is recognized but disallowed,
        # otherwise fail closed with not_in_grammar without echoing bytes.
        raise ContractError("not_in_grammar")
    payload = json.loads(text)
    task = payload["task"]
    if task not in allowed_tasks:
        raise ContractError("task_not_allowed")
    values = payload["descriptors"]
    reasons = payload["reasons"]
    nulls = {name for name, val in values.items() if val is None}
    if not reasons:
        if nulls:
            raise ContractError("nulls_do_not_match_reasons")
    else:
        if len(reasons) != 1 or reasons[0] not in REJECTED or nulls != set(values):
            raise ContractError("nulls_do_not_match_reasons")
    return payload


class WindowGate:
    """Enforce at most one accepted payload per non-overlapping `min_interval_s` cooldown."""

    def __init__(self, allowed=CLEARED, min_interval_s: float = MIN_COOLDOWN_S):
        self._allowed = _allowed_tasks(allowed)
        interval = _finite_number(min_interval_s)
        if interval is None or interval < WINDOW_S:
            raise ContractError("rate_limited")
        self._min_interval_s = interval
        self._last_s = None

    @property
    def max_bits_per_second(self) -> float:
        return capacity_bits("sustained_vowel_a") / self._min_interval_s

    def check(self, data: bytes, now_s: float) -> dict:
        now = _finite_number(now_s)
        if now is None:
            raise ContractError("rate_limited")
        if self._last_s is not None and (now - self._last_s) < self._min_interval_s:
            raise ContractError("rate_limited")
        payload = check(data, allowed=self._allowed)
        self._last_s = now
        return payload


def export(described: tuple, task: str = "sustained_vowel_a", allowed=CLEARED) -> bytes:
    """Quantize raw window scalars onto the canonical grid and return checked ASCII bytes.

    Fails closed: any unknown descriptor key raises ContractError("not_in_grammar");
    any missing, non-finite, or out-of-range descriptor emits an all-null payload with
    reason `["out_of_range"]`.
    """
    allowed_tasks = _allowed_tasks(allowed)
    if type(task) is not str or task not in TASKS:
        raise ContractError("unknown_task")
    if task not in allowed_tasks:
        raise ContractError("task_not_allowed")
    if not isinstance(described, tuple) or len(described) != 2:
        raise ContractError("not_in_grammar")
    raw, reasons = described
    if not isinstance(raw, dict):
        raise ContractError("not_in_grammar")
    if isinstance(reasons, (str, bytes)) or not isinstance(reasons, (list, tuple)):
        raise ContractError("not_in_grammar")
    reasons = list(reasons)
    if any(type(reason) is not str for reason in reasons):
        raise ContractError("not_in_grammar")

    fields = TASKS[task]
    if any(key not in fields for key in raw):
        raise ContractError("not_in_grammar")

    # Explicit rejection path -> fail closed all-null with single valid reason.
    if reasons:
        if len(reasons) != 1 or reasons[0] not in REJECTED:
            raise ContractError("not_in_grammar")
        values = {name: "null" for name in fields}
        data = _render(task, values, json.dumps(reasons, separators=(",", ":"))).encode("ascii")
        check(data, allowed=allowed_tasks)
        return data

    # Accepted path -> require all 6 scalars finite and within canonical grid bounds.
    values = {}
    out_of_range = False
    for name, (low, high, step, decimals) in fields.items():
        val = _finite_number(raw.get(name))
        if val is None:
            out_of_range = True
            break
        steps = int(round((high - low) / step))
        if low - 0.5 * step <= val <= high + 0.5 * step:
            index = int(math.floor((val - low) / step + 0.5))
        else:
            index = -1
        if 0 <= index <= steps:
            values[name] = _format_grid_value(low + index * step, decimals)
        else:
            out_of_range = True
            break

    if out_of_range:
        values = {name: "null" for name in fields}
        reasons_json = json.dumps(["out_of_range"], separators=(",", ":"))
    else:
        reasons_json = "[]"

    data = _render(task, values, reasons_json).encode("ascii")
    check(data, allowed=allowed_tasks)
    return data
