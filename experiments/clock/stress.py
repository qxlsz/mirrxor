"""Break each assumption on purpose. Does the matcher go quiet, or mislabel?

Written after the locked run, so these are exploratory. Forty sessions per row.
Run with: python3 stress.py (about ten seconds, writes stress.json)
"""
import collections
import concurrent.futures
import json
import pathlib
import random

import clockmatch
import matchers
import synthetic


def rewrite(trace, change):
    """Pass every Watch elapsed time through `change`."""
    events = []
    for kind, seen, run, body in trace.events:
        if kind == "open":
            body = change(body[0]), body[1]
        elif kind == "ping":
            sent, answered, echo = body
            body = change(sent), answered, echo and (echo[0], change(echo[1]))
        elif kind == "reading":
            body = body[:4] + (change(body[4]),)
        events.append((kind, seen, run, body))
    return trace._replace(events=events)


def backlog_out_of_order(trace, rng):
    """HealthKit hands over the readings from a suspension in random order."""
    readings = {(run, body[0]): body for kind, _, run, body in trace.events if kind == "reading"}
    batches = []
    for key in sorted(readings):
        last = batches and batches[-1][-1]
        if last and last[0] == key[0] and readings[key][4] - readings[last][4] < .05:
            batches[-1].append(key)
        else:
            batches.append([key])
    moved, source = {}, {}
    for batch in batches:
        for key, other in zip(batch, rng.sample(batch, len(batch))):
            moved[key] = (key[1],) + readings[other][1:3] + readings[key][3:]
            source[key] = trace.source[other]
    return trace._replace(source={**trace.source, **source}, events=[
        (kind, seen, run, moved[run, body[0]] if kind == "reading" else body)
        for kind, seen, run, body in trace.events])


def watch_clock_stops_in_sleep(trace, rng):
    """The app reads a Watch clock that freezes when the Watch sleeps."""
    naps = [(rng.uniform(100, 1000), rng.uniform(5, 60)) for _ in range(3)]
    return rewrite(trace, lambda t: t - sum(min(max(t - a, 0), length) for a, length in naps))


def oscillator_out_of_spec(trace, rng):
    """The Watch counts seconds 0.2% fast, four times the allowance."""
    return rewrite(trace, lambda t: t * 1.002)


def clock_steps_and_returns(trace, rng, noticed=False):
    """For 15% of readings the wall clock is 1-60 s wrong, only while measuring."""
    errors = {key: rng.choice((-1, 1)) * rng.uniform(1, 60)
              for key in sorted(trace.source) if rng.random() < .15}
    events = []
    for kind, seen, run, body in trace.events:
        if kind == "reading" and (run, body[0]) in errors:
            number, stamp, bpm, noted_wall, noted = body
            error, wrong = errors[run, number], noted_wall - noted
            measured = noted - (noted_wall - stamp)
            if noticed:
                # One clock pair as the clock changes and one as it changes back.
                events += [("open", seen, run, (measured - .1, wrong + measured - .1 + error)),
                           ("open", seen, run, (measured + .1, wrong + measured + .1))]
            body = number, stamp + error, bpm, noted_wall, noted
        events.append((kind, seen, run, body))
    return trace._replace(events=events)


def steps_reported(trace, rng):
    """The same clock errors, with a clock pair sent at every change."""
    return clock_steps_and_returns(trace, rng, noticed=True)


CASES = [(backlog_out_of_order, "lag"), (backlog_out_of_order, "combined"),
         (watch_clock_stops_in_sleep, "steady"), (watch_clock_stops_in_sleep, "combined"),
         (oscillator_out_of_spec, "steady"), (clock_steps_and_returns, "steady"),
         (steps_reported, "steady")]


def case(job):
    change, scenario = job
    total, status, sessions = collections.Counter(), collections.Counter(), 0
    for seed in range(3000, 3040):
        trace = change(synthetic.simulate(scenario, seed), random.Random(seed))
        matcher = clockmatch.Matcher()
        count, _ = synthetic.score(trace, matchers.interval(trace, matcher))
        total += count
        sessions += count["wrong"] > 0
        for window, eligible in zip(matcher.match([w[:2] for w in trace.windows]), trace.eligible):
            status[window.status] += eligible
    return dict(broken=change.__name__, scenario=scenario, eligible=total["eligible"],
                labelled=total["labelled"], wrong=total["wrong"], misplaced=total["misplaced"],
                sessions_with_a_wrong_label=sessions, eligible_status=dict(sorted(status.items())))


if __name__ == "__main__":
    with concurrent.futures.ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(case, CASES))
    pathlib.Path(__file__).with_name("stress.json").write_text(json.dumps(rows, indent=1) + "\n")
    for row in rows:
        print(f"{row['broken']:28}{row['scenario']:10}eligible {row['eligible']:5} labelled "
              f"{row['labelled']:5} wrong {row['wrong']:4} in {row['sessions_with_a_wrong_label']:2} "
              f"sessions  {row['eligible_status']}")
