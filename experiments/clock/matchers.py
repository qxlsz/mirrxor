"""Every matcher under comparison, as trace -> {window index: [(run, number), ...]}.

The first four read the current two-field line and its arrival. The last two read the
timed line. Keys identify readings for scoring only and never guide a match.
"""
import collections

import clockmatch


def current_line(trace):
    """What today's receiver could record: field values and when each line arrived."""
    keys, rows = [], []
    for kind, arrival, run, body in trace.events:
        if kind == "reading":
            keys.append((run, body[0]))
            rows.append((body[1], body[2], arrival))
    return keys, rows


def _join(keys, spans, times):
    labels = collections.defaultdict(list)
    for key, time in zip(keys, times):
        for window, span in enumerate(spans):
            if time is not None and span and span[0] <= time < span[1]:
                labels[window].append(key)
    return dict(labels)


def arrival(trace):
    """Use the window that was open when the line arrived."""
    keys, rows = current_line(trace)
    return _join(keys, [w[:2] for w in trace.windows], [seen.uptime for _, _, seen in rows])


def anchor(trace):
    """Convert Watch UTC with one wall-minus-monotonic offset taken at the start."""
    keys, rows = current_line(trace)
    first = next(seen for kind, seen, _, _ in trace.events if kind == "clocks")
    return _join(keys, [w[:2] for w in trace.windows],
                 [stamp - (first.wall - first.uptime) for stamp, _, _ in rows])


def wall(trace):
    """Closest baseline: compare Watch UTC with the Mac wall clock saved at both edges.

    Drops exact repeats, implausible lag, windows whose wall and monotonic lengths differ
    and windows that opened after the line arrived.
    """
    keys, rows = current_line(trace)
    labels, repeats = collections.defaultdict(list), set()
    for key, (stamp, bpm, seen) in zip(keys, rows):
        if (stamp, bpm) in repeats or not -1 <= seen.wall - stamp <= 60:
            continue
        repeats.add((stamp, bpm))
        for window, (start, end, opened, closed) in enumerate(trace.windows):
            if (opened <= stamp < closed and start <= seen.uptime
                    and abs((closed - opened) - (end - start)) <= .5):
                labels[window].append(key)
    return dict(labels)


def _awake_spans(trace):
    """Window edges on continuous time, or None where the Mac slept."""
    log = [seen for kind, seen, _, _ in trace.events if kind == "clocks"]
    spans = []
    for start, end, _, _ in trace.windows:
        before = max((p for p in log if p.uptime <= start), key=lambda p: p.uptime, default=None)
        after = min((p for p in log if p.uptime >= end), key=lambda p: p.uptime, default=None)
        lead = before and before.continuous - before.uptime
        steady = before and after and abs(after.continuous - after.uptime - lead) < .05
        spans.append((start + lead, end + lead) if steady else None)
    return spans


def mac_only(trace):
    """Current line with every Mac-side fix, added after the lock as a harder baseline.

    Carries one wall-clock anchor on the Mac clock that counts sleep, so Mac wall jumps
    and sleep do no harm. Drops exact repeats, implausible lag and slept windows.
    """
    keys, rows = current_line(trace)
    first = next(seen for kind, seen, _, _ in trace.events if kind == "clocks")
    times, repeats = [], set()
    for stamp, bpm, seen in rows:
        time = stamp - (first.wall - first.continuous)
        fresh = (stamp, bpm) not in repeats and -1 <= seen.continuous - time <= 60
        repeats.add((stamp, bpm))
        times.append(time if fresh else None)
    return _join(keys, _awake_spans(trace), times)


def midpoint(trace):
    """Closest published method: RFC 5905 offset at the lowest delay of eight exchanges."""
    sent_at, recent = {}, collections.defaultdict(list)
    readings, repeats = [], set()
    for kind, seen, run, body in trace.events:
        if kind == "ping":
            sent, answered, echo = body
            sent_at[run, answered] = sent, seen.continuous
            if echo:
                t1, t2 = sent_at[run, echo[0]]
                t3, t4 = echo
                recent[run].append(((t4 - t1) - (t3 - t2), ((t2 - t1) + (t3 - t4)) / 2))
        elif kind == "reading" and (run, body[1], body[2]) not in repeats:
            number, stamp, bpm, noted_wall, noted = body
            repeats.add((run, stamp, bpm))
            readings.append(((run, number), noted - (noted_wall - stamp), len(recent[run])))
    times = []
    for (run, _), elapsed, count in readings:
        nearby = recent[run][max(0, count - 8):max(count, 1)]
        times.append(elapsed + min(nearby)[1] if nearby else None)
    return _join([key for key, _, _ in readings], _awake_spans(trace), times)


def feed(matcher, event):
    """Hand one recorded event to the reference matcher."""
    kind, seen, run, body = event
    if kind == "clocks":
        matcher.mac_clocks(seen.uptime, seen.continuous)
    elif kind == "open":
        matcher.watch_clocks(run, *body)
        matcher.to_mac(run, body[0], seen.continuous)
    elif kind == "ping":
        sent, _, echo = body
        matcher.to_mac(run, sent, seen.continuous)
        if echo:
            matcher.to_watch(run, *echo)
    else:
        matcher.reading(run, *body, seen.continuous)


def labels(matcher, trace):
    found = matcher.match([w[:2] for w in trace.windows])
    return {i: [(p.run, p.number) for p in window.readings]
            for i, window in enumerate(found) if window.status == "ok"}


def interval(trace, matcher=None):
    """Reference: label a window only when every bound falls on one side of each edge."""
    matcher = matcher or clockmatch.Matcher()
    for event in trace.events:
        feed(matcher, event)
    return labels(matcher, trace)
