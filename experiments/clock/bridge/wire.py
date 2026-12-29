"""Timed messages for the Watch to iPhone to Mac path, version 1. Twin of TimedWire.swift.

The name of every time says which clock it came from.

  at_unix_us    when a reading was measured, on the Watch's wall clock, which can jump
  wall_unix_us  the sender's wall clock, read together with sent_us
  sent_us       the sender's elapsed clock, read just before the send call
  got_us        the receiver's elapsed clock, read first thing in the receive callback

An elapsed clock starts with its own walk, pairing or receiver and carries that session's
random ID, so a time from another session cannot be mistaken for one from this session.

`walk` and `sample.id` together identify one measurement. The Watch app gives the ID when it
first gets the reading. Sending it again repeats the ID, date and BPM and takes new send
stamps. No message says how well a time is known. The Mac works that out from the stamps.

Each message has exactly one accepted spelling. A decoder takes bytes only when encoding
the result gives the same bytes back, so Swift and Python accept the same set whatever
their JSON parsers allow.
"""
import json
import re

LIMIT = 512                       # bytes in one message
_ID = re.compile("[0-9a-f]{16}")
_KIND = re.compile("hello|begin|check|sample|end")
_WALL = range(1_735_689_600_000_000, 2_524_608_000_000_000)  # 2025 to 2050, counted from 1970
_ELAPSED = range(86_400_000_000)  # one day. More would be time since boot, not since a session
_WHOLE = range(2 ** 63)

# Field order is wire order. A trailing question mark means optional.
_WATCH = {"v": range(1, 2), "walk": _ID, "kind": _KIND, "sent_us": _ELAPSED, "wall_unix_us": _WALL,
          "heard?": {"phone": _ID, "sent_us": _ELAPSED, "got_us": _ELAPSED},
          "sample?": {"id": range(1, 1_000_001), "at_unix_us": _WALL, "mbpm": range(1, 300_001)}}
MESSAGES = {
    "watch": _WATCH,
    "phone_reply": {"v": range(1, 2), "phone": _ID, "sent_us": _ELAPSED},
    "phone_line": {"v": range(1, 2), "phone": _ID, "sent_us": _ELAPSED, "wall_unix_us": _WALL,
                   "heard?": {"mac": _ID, "sent_us": _ELAPSED, "got_us": _ELAPSED},
                   "relay?": {"got_us": _ELAPSED, "message": _WATCH}},
    "mac_reply": {"v": range(1, 2), "mac": _ID, "sent_us": _ELAPSED},
}


class WireError(ValueError):
    """Refused bytes. The text is `malformed`, `version` or `epoch`."""


def encode(name, message):
    """Return the one accepted spelling of a message, without a newline."""
    data, timely = _spell(name, message)
    if not timely:
        raise WireError("epoch")
    return data


def decode(name, data):
    """Return the message as a dict, or raise WireError."""
    version = re.match(rb'\{"v":([0-9]{1,9}),', data)
    if not version or len(data) > LIMIT:
        raise WireError("malformed")
    if version[1] != b"1":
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
        elif type(item) is not str or not rule.fullmatch(item):
            raise WireError("malformed")
        result[name] = item
    if "kind" in names and (result["kind"] == "sample") != ("sample" in result):
        raise WireError("malformed")
    return result
