"""A personal correction of frozen v0.4 that has to keep earning its place.

    off -> collect -> shadow -> active -> frozen
                         ^         |
                         +---------+  no fresh label for three days

Only `active` changes a reading, by one offset that was fixed before it was
tested. Every other state shows v0.4 as it is. `frozen` is final. Only a person
can leave it, by erasing everything and enrolling again.

The guard reads no clock, file, network or random number. The same events always
give the same readings. Research prototype, connected to nothing.
"""
from hashlib import sha256
import json
from math import fsum, isfinite, prod
from statistics import median

SPAN, DAY = 20, 86400       # seconds in a window and in a day
SCHEMA = "personal-guard/1 for pulse v0.4"


def number(x):
    return type(x) in (int, float) and isfinite(x)


def vote(offset, raw, bpm):
    """Share of the offset by which it moves a reading towards the label, -1 to 1."""
    return (abs(raw - bpm) - abs(raw + offset - bpm)) / abs(offset)


class Guard:
    FIT_LABELS, FIT_DAYS = 10, 3
    LEAST, CAP = 2, 10              # BPM, the smallest offset worth testing and the largest allowed
    MARGIN = 5                      # BPM around the fitted readings where the offset applies
    BET, BAR = .75, 20              # stake per shadow day, and the odds that end the shadow stage
    NOISE, STEP, LIMIT = 2.5, 1.25, 4   # BPM error of one label, most evidence it carries, alarm level
    MISS, MISSES, RECENT = 15, 4, 6     # camera and Watch over 15 BPM apart in 4 of 6 labels
    LEASE, LATE = 3 * DAY, DAY      # how long an offset lives without a label, and a label without a window

    def __init__(self):
        self._forget("off")

    def _forget(self, state, reason=""):
        """Drop everything except the two values given."""
        self.state, self.reason = state, reason
        self.since = self.now = self.fresh = 0      # enrolment, latest event, latest counted label
        self.last = self.first = -1                 # latest window, first day that may be evidence
        self.windows, self.ids = {}, {}             # unlabelled readings and labels already seen
        self.fit, self.days = [], {}                # labels to fit, shadow votes by day
        self.offset = self.low = self.high = 0.0
        self.against, self.misses = 0.0, []

    def enroll(self, now):
        """Start collecting from nothing. For a person's explicit choice, never for an alarm."""
        if self.state != "off" or not number(now):
            raise ValueError("erase before enrolling again")
        self._forget("collect")
        self.since = self.now = now

    def erase(self):
        """Withdraw. What remains equals a guard that was never used."""
        self._forget("off")

    @property
    def live(self):
        return self.state == "active"

    def window(self, start, raw):
        """Record one window of the fixed 20 s grid and return the BPM to show.

        None stays None. Anything out of order or off the grid shows v0.4 and is not kept.
        """
        if self.state in ("off", "frozen") or not number(start) or not number(raw):
            return raw
        index, rest = divmod(start, SPAN)
        if rest or index <= self.last or start < self.since or start + SPAN < self.now:
            return raw
        self._advance(start + SPAN)
        self.last = index
        if start // DAY >= self.first:
            self.windows[index] = raw
        if self.live and self.low <= raw <= self.high:
            return min(180, max(42, raw + self.offset))
        return raw

    def label(self, now, id, source, earliest, latest, bpm):
        """Weigh one Watch reading and say what became of it.

        Hand it over once its window has been recorded. `id` names the measurement and is the
        same on every copy. `earliest` and `latest` bound its time on this Mac's clock.
        """
        if self.state in ("off", "frozen"):
            return self.state
        if not all(map(number, (now, earliest, latest, bpm))):
            return "malformed"
        if now < self.now:
            return "time"
        self._advance(now)
        raw = self._admit(now, id, source, earliest, latest, bpm)
        if isinstance(raw, str):
            return raw
        if self.state != "collect" and not self.low <= raw <= self.high:
            return "outside"        # the offset is not applied there, so this says nothing about it
        miss = abs(bpm - raw) > self.MISS
        if self.state != "collect":
            self.misses = (self.misses + [miss])[-self.RECENT:]
            if sum(self.misses) >= self.MISSES:
                self._freeze("mismatch")
        if miss:
            return "mismatch"
        self.fresh = max(self.fresh, earliest)
        if id is not None:
            self.ids[id] = bpm
        self._weigh(int(earliest // DAY), raw, bpm)
        return "counted"

    def _admit(self, now, id, source, earliest, latest, bpm):
        """The reading this label belongs to, or why the label is refused."""
        if not isinstance(id, str) or not id:
            return "no id"
        if id in self.ids:
            counted = self.ids[id]
            if counted is None or abs(counted - bpm) <= .5:
                return "copy"
            self._freeze("conflict")    # one measurement, two values, and one of them was used
            return "conflict"
        self.ids[id] = None             # used up, whatever happens next
        if source != "eligible":
            return "source"
        if not 30 <= bpm <= 210:
            return "range"
        index = earliest // SPAN
        if not self.since <= earliest <= latest <= now <= earliest + self.LATE or latest // SPAN != index:
            return "time"
        return self.windows.pop(index, "no window")

    def _advance(self, now):
        self.now = now
        while self.windows:
            oldest = next(iter(self.windows))
            if now <= (oldest + 1) * SPAN + self.LATE:
                break
            del self.windows[oldest]
        if self.live and now - self.fresh > self.LEASE:
            self._lapse(now // DAY)

    def _lapse(self, today):
        """Nobody has checked the offset lately. Test it again from nothing."""
        self.state, self.first = "shadow", today
        self.windows, self.days, self.against, self.misses = {}, {}, 0.0, []

    def _weigh(self, day, raw, bpm):
        if self.state == "collect":
            self.fit.append([day, raw, bpm])
            self._fix()
            return
        v = vote(self.offset, raw, bpm)
        if self._turned(v):
            self._freeze("labels turned")
        elif not self.live:
            self.days.setdefault(day, []).append(v)
            if self._proven():
                self.state, self.days = "active", {}

    def _fix(self):
        """Fix the offset as the drift trial did: daily medians, shrunk by D / (D + 1)."""
        days = {}
        for day, raw, bpm in self.fit:
            days.setdefault(day, []).append(bpm - raw)
        if len(self.fit) < self.FIT_LABELS or len(days) < self.FIT_DAYS:
            return
        offset = fsum(map(median, days.values())) / (len(days) + 1)
        if abs(offset) < self.LEAST:
            self._freeze("nothing to correct")
            return
        readings = [raw for _, raw, _ in self.fit]
        self.offset = min(self.CAP, max(-self.CAP, offset))
        self.low, self.high = min(readings) - self.MARGIN, max(readings) + self.MARGIN
        # Evidence starts tomorrow, since the rest of today shares the fitted day's bias.
        self.state, self.fit, self.windows, self.first = "shadow", [], {}, self.now // DAY + 1

    def _proven(self):
        """Bet on the offset once a day, using only days that no late label can still change.

        If the offset does not help, the stake cannot be expected to grow, whatever the errors
        look like. It then ever reaches 20 times its start with probability 1 in 20 at most.
        """
        closed = [v for d, v in self.days.items() if (d + 1) * DAY + self.LATE <= self.now]
        return prod(1 + self.BET * fsum(v) / len(v) for v in closed) >= self.BAR

    def _turned(self, v):
        """Page's CUSUM of the log likelihood ratio of no bias against the fitted one."""
        weight = min(self.STEP, self.offset ** 2 / (2 * self.NOISE ** 2))
        self.against = max(0.0, self.against - weight * v)
        return self.against >= self.LIMIT

    def _freeze(self, reason):
        self._forget("frozen", reason)

    def dump(self):
        """The whole state as text, for a restart."""
        body = json.dumps(dict(vars(self), schema=SCHEMA, windows=list(self.windows.items()),
                               days=list(self.days.items())), sort_keys=True, allow_nan=False)
        return sha256(body.encode()).hexdigest() + body

    @classmethod
    def load(cls, text):
        """Restore a dump. Anything damaged or written for another decoder gives a guard that is off."""
        guard = cls()
        try:
            body = text[64:]
            values = json.loads(body) if sha256(body.encode()).hexdigest() == text[:64] else {}
        except (TypeError, ValueError, AttributeError):
            return guard
        if values.pop("schema", None) == SCHEMA:
            values["windows"], values["days"] = dict(values["windows"]), dict(values["days"])
            vars(guard).update(values)
        return guard
