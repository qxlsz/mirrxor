"""Timed messages for the Watch to iPhone to Mac path, version 2.

Clocks, names of times and the rule of one accepted spelling are those of version 1, see bridge/wire.py. New is
what says which run of a clock spoke, which reading is meant and where the reading came from.

  ..._clock_run_id    one run of one elapsed clock. Drawn together with the clock's start and never stored
  sample_id           one reading. Sending it again repeats its whole stamp and takes new send times
  number              counts every reading the app is handed in this run, from 1, before the app drops any
  previous_sample_id  the ID given just before it, so a lost reading shows even if its number was given again
  source_provenance   the answer of the source check. Only an eligible reading brings its BPM along
  workout_mode        whether a workout was running. The phone's own desk readings always say false

An ID is a random UUID, version 4. Versions 1, 6 and 7 would give away when, or on what device, it was made.
No message says how well a time is known. The Mac works that out.
"""
import json
import re

from bridge.wire import _ELAPSED, _WALL, _WHOLE, WireError

LIMIT = 1024  # bytes in one message
ID = re.compile("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
SOURCES = ("eligible", "unknown", "excluded")
_VERSION, _KIND, _SOURCE = range(2, 3), re.compile("hello|begin|check|sample|end"), re.compile("|".join(SOURCES))

# Field order is wire order. A trailing question mark means optional.
_READING = {"sample_id": ID, "at_unix_us": _WALL, "workout_mode": bool, "source_provenance": _SOURCE,
            "mbpm?": range(1, 300_001)}
_WATCH = {"v": _VERSION, "watch_clock_run_id": ID, "kind": _KIND, "sent_us": _ELAPSED, "wall_unix_us": _WALL,
          "heard?": {"phone_clock_run_id": ID, "sent_us": _ELAPSED, "got_us": _ELAPSED},
          "sample?": {"number": range(1, 1_000_001), "previous_sample_id?": ID, **_READING}}
MESSAGES = {
    "watch": _WATCH,
    "phone_reply": {"v": _VERSION, "phone_clock_run_id": ID, "sent_us": _ELAPSED},
    "phone_line": {"v": _VERSION, "phone_clock_run_id": ID, "sent_us": _ELAPSED, "wall_unix_us": _WALL,
                   "heard?": {"mac_clock_run_id": ID, "sent_us": _ELAPSED, "got_us": _ELAPSED},
                   "relay?": {"got_us": _ELAPSED, "message": _WATCH},
                   "desk?": _READING},
    "mac_reply": {"v": _VERSION, "mac_clock_run_id": ID, "sent_us": _ELAPSED},
}


def encode(name, message):
    """Return the one accepted spelling of a message, without a newline."""
    data, timely = _spell(name, message)
    if not timely:
        raise WireError("epoch")
    return data


def decode(name, data):
    """Return the message as a dict, or raise WireError with `malformed`, `version` or `epoch`."""
    version = re.match(rb'\{"v":([0-9]{1,9}),', data)
    if not version or len(data) > LIMIT:
        raise WireError("malformed")
    if version[1] != b"2":
        raise WireError("version")
    try:
        message = json.loads(data.decode())
        spelled, timely = _spell(name, message)
    except (ValueError, RecursionError):
        spelled = None
    if spelled != data:
        raise WireError("malformed")
    if not timely:
        raise WireError("epoch")
    return message


def _spell(name, message):
    epochs = []
    data = json.dumps(_copy(MESSAGES[name], message, epochs), separators=(",", ":")).encode()
    if len(data) > LIMIT:
        raise WireError("malformed")
    return data, all(epochs)


def _copy(spec, value, epochs):
    """Copy an object in wire order. Note whether each time lies in its clock's range."""
    names = {field.rstrip("?") for field in spec}
    if type(value) is not dict or not value.keys() <= names:
        raise WireError("malformed")
    result = {}
    for field, rule in spec.items():
        name = field.rstrip("?")
        if name not in value:
            if field == name:
                raise WireError("malformed")
            continue
        item = value[name]
        if type(rule) is dict:
            item = _copy(rule, item, epochs)
        elif type(rule) is range:
            clock = rule in (_WALL, _ELAPSED)
            if type(item) is not int or item not in (_WHOLE if clock else rule):
                raise WireError("malformed")
            if clock:
                epochs.append(item in rule)
        elif rule is bool:
            if type(item) is not bool:
                raise WireError("malformed")
        elif type(item) is not str or not rule.fullmatch(item):
            raise WireError("malformed")
        result[name] = item
    if not _sound(names, result):
        raise WireError("malformed")
    return result


def _sound(names, made):
    """Rules that no single field can state."""
    if "kind" in names:
        return (made["kind"] == "sample") == ("sample" in made)
    if "sample_id" in names:
        return (("mbpm" in made) == (made["source_provenance"] == "eligible")
                and ("number" not in names or (made["number"] > 1) == ("previous_sample_id" in made)))
    if "desk" in names:
        return "desk" not in made or ("relay" not in made and not made["desk"]["workout_mode"])
    return True
