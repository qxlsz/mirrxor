"""Apple Watch Shortcut payload & <= 5 s phone clock-skew validator.

Mirrors the exact validation and clock-skew classification rules of
webapp/lib/shortcut.mjs (commit 462a672) and webapp/public/watch.js,
plus strict session-replay monotonicity and fail-closed diagnostics.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

MAX_CLOCK_SKEW_MS: int = 5000
MIN_PHONE_TIME_MS: int = 946_684_800_000  # 2000-01-01T00:00:00Z
MAX_READINGS: int = 500
MAX_PAYLOAD_BYTES: int = 256 * 1024

_ISO_TS_RE = re.compile(
    r"^(\d{4})-(\d\d)-(\d\d)T([0-2]\d):([0-5]\d):([0-5]\d)"
    r"(?:\.(\d{1,9}))?(Z|([+-])(\d\d):?(\d\d))$"
)
_NUMERIC_STR_RE = re.compile(r"^\d{1,3}([.,]\d+)?$")
_BPM_UNIT_RE = re.compile(
    r"^(bpm|(?:beats?|count|1)?\s*/\s*min(?:ute)?|beats per minute)$",
    re.IGNORECASE,
)
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def classify_clock_skew(
    server_now_ms: int,
    phone_now_ms: Optional[int],
) -> Tuple[Optional[int], str]:
    """Match webapp/lib/shortcut.mjs classifyClockSkew(serverNowMs, phoneNowMs)."""
    if phone_now_ms is None:
        return None, "unknown"
    skew_ms = int(round(server_now_ms - phone_now_ms))
    status = "ok" if abs(skew_ms) <= MAX_CLOCK_SKEW_MS else "warn_skew"
    return skew_ms, status


def format_skew_notice(clock_skew_ms: Optional[int], clock_skew_status: str) -> str:
    """Match webapp/public/watch.js skewNotice wording for operator remediation."""
    if clock_skew_status != "warn_skew" or clock_skew_ms is None:
        return ""
    seconds = abs(clock_skew_ms) / 1000.0
    offset = f"{round(seconds)}" if seconds >= 10 else f"{seconds:.1f}"
    direction = "behind" if clock_skew_ms > 0 else "ahead"
    return (
        f"Phone clock is about {offset} s {direction}; "
        "turn on Set Automatically before comparing."
    )


def parse_timestamp_ms(value: Any) -> int:
    """Parse safe integer epoch ms or strict ISO-8601 timestamp with explicit TZ."""
    if isinstance(value, bool):
        raise ValueError("Timestamp cannot be a boolean")
    if isinstance(value, int):
        if abs(value) > 9_007_199_254_740_991:
            raise ValueError("Timestamp integer exceeds safe JS integer bounds")
        return value
    if not isinstance(value, str):
        raise ValueError(f"Timestamp must be ISO-8601 string or epoch ms, got {type(value).__name__}")

    match = _ISO_TS_RE.match(value)
    if not match:
        raise ValueError("Timestamp is not a valid ISO-8601 string with UTC offset")

    year = int(match.group(1))
    month = int(match.group(2))
    day = int(match.group(3))
    hour = int(match.group(4))
    minute = int(match.group(5))
    second = int(match.group(6))
    frac = match.group(7) or ""
    tz_raw = match.group(8)
    if hour > 23:
        raise ValueError("Timestamp hour out of range (0-23)")

    # Validate exact calendar date (rejects e.g. 2026-02-30)
    micro = int((frac + "000000")[:6])
    if tz_raw == "Z":
        tz = timezone.utc
    else:
        sign = 1 if match.group(9) == "+" else -1
        tz_h = int(match.group(10))
        tz_m = int(match.group(11))
        if tz_h > 23 or tz_m > 59:
            raise ValueError("Timestamp timezone offset out of range")
        from datetime import timedelta

        tz = timezone(timedelta(minutes=sign * (tz_h * 60 + tz_m)))

    try:
        dt = datetime(year, month, day, hour, minute, second, micro, tzinfo=tz)
    except ValueError as exc:
        raise ValueError(f"Invalid calendar timestamp: {exc}") from None

    # Truncate toward epoch milliseconds to match JS Date.parse behavior
    epoch_ms = int(math.floor(dt.timestamp() * 1000.0 + 1e-6))
    return epoch_ms


def _parse_phone_time(value: Any) -> int:
    if isinstance(value, str):
        ts = parse_timestamp_ms(value.strip())
        if ts < MIN_PHONE_TIME_MS:
            raise ValueError("Phone timestamp precedes year 2000")
        return ts
    if isinstance(value, int) and not isinstance(value, bool) and value >= MIN_PHONE_TIME_MS:
        return value
    raise ValueError("Invalid phoneTime value")


def _extract_phone_time_line(rows: Any) -> Tuple[Any, Optional[int]]:
    if not isinstance(rows, str):
        return rows, None
    kept: List[str] = []
    phone_time: Optional[int] = None
    stripped = rows.strip()
    if not stripped:
        return "", None
    for line in re.split(r"\r?\n", stripped):
        if line.startswith("PHONE_TIME|"):
            if phone_time is not None:
                raise ValueError("Duplicate PHONE_TIME header line in Shortcut text")
            val = line[len("PHONE_TIME|"):].strip()
            if not val or "|" in val:
                raise ValueError("Malformed PHONE_TIME header line")
            phone_time = _parse_phone_time(val)
        else:
            kept.append(line)
    return "\n".join(kept), phone_time


def _normalize_rows(
    rows: Any,
    *,
    oxygen: bool,
    now_ms: int,
    enforce_window_bounds: bool = True,
) -> Tuple[List[List[Any]], List[Dict[str, Any]]]:
    """Normalize Shortcut rows following webapp/lib/shortcut.mjs normalize()."""
    errors: List[Dict[str, Any]] = []
    if isinstance(rows, str):
        stripped = rows.strip()
        parsed_rows: List[Any] = (
            [line.split("|") for line in re.split(r"\r?\n", stripped)]
            if stripped
            else []
        )
    elif isinstance(rows, list):
        parsed_rows = rows
    elif isinstance(rows, Mapping):
        parsed_rows = [rows]
    else:
        return [], [{"code": "ERR_SHORTCUT_ROWS_TYPE", "message": "Samples must be an array, object, or pipe-delimited string"}]

    if len(parsed_rows) > MAX_READINGS:
        return [], [{"code": "ERR_SHORTCUT_TOO_MANY_ROWS", "message": f"Sample count {len(parsed_rows)} exceeds maximum {MAX_READINGS}"}]

    normalized: List[List[Any]] = []
    for idx, row in enumerate(parsed_rows):
        try:
            if isinstance(row, list):
                if len(row) == 4:
                    a, b, raw, source = row
                    unit = "%" if oxygen else "bpm"
                elif len(row) == 5:
                    a, b, raw, unit, source = row
                else:
                    raise ValueError(f"Expected 4 or 5 fields in array row, got {len(row)}")
            elif isinstance(row, Mapping):
                a = row.get("start")
                b = row.get("end")
                raw = row.get("value") if "value" in row and row.get("value") is not None else row.get("bpm")
                if "unit" in row and row.get("unit") is not None:
                    unit = row.get("unit")
                else:
                    unit = ("%" if oxygen else "bpm") if row.get("bpm") is not None else ""
                source = row.get("source")
            else:
                raise ValueError("Row must be an object or array")

            start_ms = parse_timestamp_ms(a)
            end_ms = parse_timestamp_ms(b)
            if start_ms > end_ms:
                raise ValueError(f"Sample start ({start_ms}) exceeds end ({end_ms})")
            if enforce_window_bounds and not (now_ms - 3_900_000 <= start_ms and end_ms <= now_ms + 60_000):
                raise ValueError("Sample timestamps fall outside allowed Shortcut ingest horizon [-65 min, +1 min]")
            if not isinstance(source, str) or not source.strip() or len(source) > 128 or _CTRL_CHAR_RE.search(source):
                raise ValueError("Sample source must be a non-empty printable string (<= 128 chars)")
            if not isinstance(unit, str):
                raise ValueError("Sample unit must be a string")

            val: float
            if isinstance(raw, bool) or raw is None:
                raise ValueError("Sample value is missing or boolean")
            if isinstance(raw, str):
                trimmed = raw.strip()
                if not _NUMERIC_STR_RE.match(trimmed):
                    raise ValueError("Sample numeric string is malformed")
                val = float(trimmed.replace(",", "."))
            elif isinstance(raw, (int, float)):
                val = float(raw)
            else:
                raise ValueError("Sample value must be numeric")

            if not math.isfinite(val):
                raise ValueError("Sample value is not finite")

            if oxygen:
                if unit.strip() != "%" or val <= 0.0 or val > 100.0:
                    raise ValueError("Oxygen sample out of range or unit != '%'")
                if val <= 1.0:
                    val *= 100.0
            else:
                if not _BPM_UNIT_RE.match(unit.strip()) or val < 25.0 or val > 250.0:
                    raise ValueError(f"Heart rate sample out of plausible Shortcut range [25, 250] BPM or invalid unit (got {val})")

            normalized.append([start_ms, end_ms, val, source.strip()])
        except ValueError as exc:
            errors.append({
                "index": idx,
                "code": "ERR_SHORTCUT_ROW_INVALID",
                "message": f"Row {idx}: {exc}",
            })

    return normalized, errors


def _reject_nan_constant(token: str) -> None:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def validate_shortcut_file(
    path: Path,
    *,
    session_start_epoch_ms: int,
    require_clock_check: bool = True,
) -> Dict[str, Any]:
    """Validate an Apple Watch Shortcut JSON payload fail-closed.

    Returns a structured dict containing clock-skew classification, errors,
    plain-English diagnostics, and (only when ok=True) relative times_s & bpms.
    """
    errors: List[Dict[str, Any]] = []
    diagnostics: List[str] = []

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        return {
            "ok": False,
            "source_type": "watch_shortcut",
            "clock_skew_ms": None,
            "clock_skew_status": "unknown",
            "sample_count": 0,
            "oxygen_count": 0,
            "sources": [],
            "times_s": [],
            "bpms": [],
            "errors": [{"code": "ERR_SHORTCUT_IO", "message": f"Cannot read Shortcut file: {exc}"}],
            "diagnostics": [f"Apple Watch Shortcut file could not be read: {exc}"],
        }

    if len(raw_bytes) > MAX_PAYLOAD_BYTES:
        return {
            "ok": False,
            "source_type": "watch_shortcut",
            "clock_skew_ms": None,
            "clock_skew_status": "unknown",
            "sample_count": 0,
            "oxygen_count": 0,
            "sources": [],
            "times_s": [],
            "bpms": [],
            "errors": [{"code": "ERR_SHORTCUT_PAYLOAD_TOO_LARGE", "message": f"Payload size {len(raw_bytes)} exceeds 256 KiB limit"}],
            "diagnostics": ["Apple Watch Shortcut payload exceeds the 256 KiB safety limit."],
        }

    try:
        body = json.loads(raw_bytes.decode("utf-8"), parse_constant=_reject_nan_constant)
    except (UnicodeDecodeError, ValueError) as exc:
        return {
            "ok": False,
            "source_type": "watch_shortcut",
            "clock_skew_ms": None,
            "clock_skew_status": "unknown",
            "sample_count": 0,
            "oxygen_count": 0,
            "sources": [],
            "times_s": [],
            "bpms": [],
            "errors": [{"code": "ERR_SHORTCUT_MALFORMED_JSON", "message": f"Malformed Shortcut JSON: {exc}"}],
            "diagnostics": ["Apple Watch Shortcut payload is malformed JSON and was rejected fail-closed."],
        }

    if not isinstance(body, Mapping):
        return {
            "ok": False,
            "source_type": "watch_shortcut",
            "clock_skew_ms": None,
            "clock_skew_status": "unknown",
            "sample_count": 0,
            "oxygen_count": 0,
            "sources": [],
            "times_s": [],
            "bpms": [],
            "errors": [{"code": "ERR_SHORTCUT_SCHEMA", "message": "Top-level Shortcut payload must be a JSON object"}],
            "diagnostics": ["Apple Watch Shortcut payload must be a JSON object."],
        }

    # Server timestamp (reference Mac/server clock at Shortcut push time)
    raw_server_now = body.get("serverNowMs")
    if raw_server_now is None:
        errors.append({"code": "ERR_MISSING_SERVER_NOW", "message": "Missing serverNowMs for clock-skew validation"})
        server_now_ms = session_start_epoch_ms
    else:
        try:
            server_now_ms = parse_timestamp_ms(raw_server_now)
        except ValueError as exc:
            errors.append({"code": "ERR_INVALID_SERVER_NOW", "message": f"Invalid serverNowMs: {exc}"})
            server_now_ms = session_start_epoch_ms

    # Phone timestamp (from header, body.phoneTime, or PHONE_TIME| line)
    header_phone_ms: Optional[int] = None
    body_phone_ms: Optional[int] = None
    line_phone_ms: Optional[int] = None

    if "headerPhoneTime" in body and body["headerPhoneTime"] is not None:
        try:
            header_phone_ms = _parse_phone_time(body["headerPhoneTime"])
        except ValueError as exc:
            errors.append({"code": "ERR_INVALID_PHONE_TIME", "message": f"Invalid headerPhoneTime: {exc}"})

    if "phoneTime" in body and body["phoneTime"] is not None:
        try:
            body_phone_ms = _parse_phone_time(body["phoneTime"])
        except ValueError as exc:
            errors.append({"code": "ERR_INVALID_PHONE_TIME", "message": f"Invalid phoneTime: {exc}"})

    raw_samples = body.get("samples", [])
    try:
        sample_rows, line_phone_ms = _extract_phone_time_line(raw_samples)
    except ValueError as exc:
        errors.append({"code": "ERR_INVALID_PHONE_TIME_LINE", "message": str(exc)})
        sample_rows = []

    phone_now_ms = (
        header_phone_ms
        if header_phone_ms is not None
        else (body_phone_ms if body_phone_ms is not None else line_phone_ms)
    )
    clock_skew_ms, clock_skew_status = classify_clock_skew(server_now_ms, phone_now_ms)

    samples, sample_errors = _normalize_rows(
        sample_rows,
        oxygen=False,
        now_ms=server_now_ms,
        enforce_window_bounds=True,
    )
    errors.extend(sample_errors)

    oxygen, oxy_errors = _normalize_rows(
        body.get("oxygen", []),
        oxygen=True,
        now_ms=server_now_ms,
        enforce_window_bounds=True,
    )
    errors.extend(oxy_errors)

    if not samples and not sample_errors:
        errors.append({"code": "ERR_SHORTCUT_NO_SAMPLES", "message": "Shortcut payload contains zero heart rate samples"})

    if len(samples) + len(oxygen) > MAX_READINGS:
        errors.append({
            "code": "ERR_SHORTCUT_TOO_MANY_ROWS",
            "message": f"Combined HR + oxygen readings ({len(samples) + len(oxygen)}) exceed {MAX_READINGS}",
        })

    # Enforce monotonic non-decreasing sample end timestamps (catch out-of-order streams)
    for idx in range(1, len(samples)):
        if samples[idx][1] < samples[idx - 1][1]:
            errors.append({
                "index": idx,
                "code": "ERR_SHORTCUT_OUT_OF_ORDER",
                "message": (
                    f"Sample {idx} end timestamp ({samples[idx][1]} ms) precedes "
                    f"previous sample ({samples[idx - 1][1]} ms)"
                ),
            })

    # Clock-skew gate (fail-closed if > 5000 ms or missing when required)
    if clock_skew_status == "warn_skew":
        notice = format_skew_notice(clock_skew_ms, clock_skew_status)
        errors.append({
            "code": "ERR_CLOCK_SKEW_EXCEEDED",
            "message": (
                f"Phone clock skew {clock_skew_ms} ms exceeds +/-{MAX_CLOCK_SKEW_MS} ms gate. {notice}"
            ),
        })
        diagnostics.append(
            f"Clock-skew gate failed ({clock_skew_ms:+d} ms vs +/-{MAX_CLOCK_SKEW_MS} ms limit): {notice}"
        )
    elif clock_skew_status == "unknown" and require_clock_check:
        errors.append({
            "code": "ERR_CLOCK_SKEW_UNKNOWN",
            "message": "Missing phone clock timestamp; unchecked wall clocks cannot be paired for 20 s windows.",
        })
        diagnostics.append(
            "Apple Watch Shortcut payload omitted phoneTime; unchecked wall clocks fail closed for 20 s pairing."
        )

    if errors:
        for err in errors:
            msg = err["message"]
            if msg not in diagnostics:
                diagnostics.append(msg)
        return {
            "ok": False,
            "source_type": "watch_shortcut",
            "clock_skew_ms": clock_skew_ms,
            "clock_skew_status": clock_skew_status,
            "sample_count": len(samples),
            "oxygen_count": len(oxygen),
            "sources": sorted({row[3] for row in samples}),
            "times_s": [],
            "bpms": [],
            "errors": errors,
            "diagnostics": diagnostics,
        }

    # All gates passed: emit relative timestamps (using sample end_ms per Watch optical lag contract)
    times_s = [round((row[1] - session_start_epoch_ms) / 1000.0, 6) for row in samples]
    bpms = [float(row[2]) for row in samples]
    return {
        "ok": True,
        "source_type": "watch_shortcut",
        "clock_skew_ms": clock_skew_ms,
        "clock_skew_status": clock_skew_status,
        "sample_count": len(samples),
        "oxygen_count": len(oxygen),
        "sources": sorted({row[3] for row in samples}),
        "times_s": times_s,
        "bpms": bpms,
        "errors": [],
        "diagnostics": [
            f"Apple Watch Shortcut verified: {len(samples)} HR sample(s), phone clock skew {clock_skew_ms:+d} ms (ok)."
        ],
    }
