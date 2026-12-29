"""Looked at after the locked run, to explain its failures. Nothing here is a test.

The changes were chosen because the guard had failed, so numbers from this file only
say what a later trial could lock and try on fresh seeds.

    python3 experiments/personal_guard/explore.py
"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import os

import bench
from guard import DAY, Guard
import report
import rivals
from trajectories import CHANGE, person, simulate

SEED, PEOPLE = 2000, 2000


class Hold(Guard):
    """After a reading outside the fitted range, shows v0.4 for ten minutes and takes no evidence."""
    HOLD = 600

    def _forget(self, state, reason=""):
        super()._forget(state, reason)
        self.held = 0

    def window(self, start, raw):
        ready = self.state in ("shadow", "active") and raw is not None
        shown = super().window(start, raw)
        if ready and self.state in ("shadow", "active"):
            if not self.low <= raw <= self.high:
                self.held = start + self.HOLD
            elif start < self.held:
                self.windows.pop(self.last, None)
                return raw
        return shown


class Quick(Guard):
    """Alarm level 3 in place of 4."""
    LIMIT = 3


class QuickHold(Hold):
    LIMIT = 3


class Eager(QuickHold):
    """The same, live at odds of 10 in place of 20."""
    BAR = 10


CHANGES = {"guard": Guard, "hold": Hold, "alarm at 3": Quick, "hold, alarm at 3": QuickHold,
           "hold, alarm at 3, odds of 10": Eager}
rivals.POLICIES.update(CHANGES)


def cause(job):
    """Where harm comes from in `exercise` on the scored seed, for the locked guard."""
    out = Counter()
    for index in range(*job):
        guard, live = Guard(), None
        guard.enroll(DAY)
        for time, kind, data, truth in simulate(person(bench.SEED, index), "exercise"):
            if live is None and time >= CHANGE * DAY:
                live = guard.live
            if kind == "label":
                guard.label(*data)
                continue
            shown, raw = guard.window(*data), data[1]
            if raw is not None and time >= CHANGE * DAY:
                worse = abs(shown - truth) - abs(raw - truth) > 2 + 1e-9
                out["harmed"] += worse
                out["harmed after exercise"] += worse and data[0] % DAY >= 14 * 3600
        out["live on day 31"] += live
        out["of those live on day 60"] += live and guard.live
    return out


def main():
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        total = Counter()
        for part in pool.map(cause, [(a, a + 50) for a in range(0, PEOPLE, 50)]):
            total.update(part)
        print("Exercise, scored seed, %s\n" % ", ".join("%s %d" % (k, v) for k, v in total.items()))
        scores = bench.score(pool, SEED, PEOPLE, list(CHANGES))
    body = []
    for name, cells in scores.items():
        gates = bench.gates(cells)
        body.append([name, report.signed(cells["clean"]["gain"][0]), report.percent(cells["clean"]["alarm"][0]),
                     report.percent(report.half(cells["exercise"], "over2")), report.top(cells, "over2"),
                     report.stops(cells["swap"]), report.stops(cells["new setup"]), report.verdict(gates)])
    print(report.rows(["Exploratory, seed %d" % SEED, "Clean gain, BPM", "False rollback", "Harm over 2 BPM, exercise",
                       "Worst harm over 2 BPM", "Pairs to stop, swap", "Pairs to stop, new setup", "Gates failed"], body))


if __name__ == "__main__":
    main()
