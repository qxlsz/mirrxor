"""Local, prospective calibration for frozen v0.4. See docs/webcam-learning.md."""

from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3
from statistics import mean
from threading import RLock

from .baseline import Window, fit


DAY = 86400
TRAIN = 10
ARMS = ("raw", "bias", "median", "corrected")
SCHEMA = """
CREATE TABLE IF NOT EXISTS state (
    cutoff INTEGER, decision TEXT DEFAULT 'pending', active INTEGER DEFAULT 0
);
INSERT INTO state (cutoff) SELECT NULL WHERE NOT EXISTS (SELECT 1 FROM state);
CREATE TABLE IF NOT EXISTS observations (
    end REAL PRIMARY KEY, start REAL, raw REAL, accepted INTEGER,
    phase TEXT, label REAL
);
CREATE INDEX IF NOT EXISTS paired ON observations(phase, end);
CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY, stamp REAL UNIQUE);
CREATE TABLE IF NOT EXISTS consent (id BLOB);
INSERT INTO consent SELECT randomblob(16) WHERE NOT EXISTS (SELECT 1 FROM consent);
"""


def _valid(x, lo=0, hi=253402300799):
    return type(x) in (int, float) and lo <= x <= hi


def _key(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected a stable nonempty opaque ID")
    return sha256(value.strip().encode()).hexdigest()


def _correct(model, raw):
    delta = model.offset + model.slope_adjustment * (raw - model.center)
    return min(180, max(40, raw + min(10, max(-10, delta))))


def _scores(rows, model):
    errors = {arm: [] for arm in ARMS}
    for _, raw, label in rows:
        if raw is None:
            continue
        predictions = raw, raw + model.offset, model.constant, _correct(model, raw)
        for arm, prediction in zip(ARMS, predictions):
            errors[arm].append(abs(prediction - label))
    return {arm: dict(mae=mean(e) if e else None,
                      large_errors=sum(v >= 10 for v in e))
            for arm, e in errors.items()}


def _wins(scores):
    candidate = scores["corrected"]
    return all(candidate["mae"] + 1 <= scores[arm]["mae"]
               and candidate["large_errors"] <= scores[arm]["large_errors"]
               for arm in ARMS[:-1])


class PersonalCalibration:
    """One instance per local profile. Reopen to change consent."""

    def __init__(self, directory, user_id, *, opted_in=False):
        self._user = _key(user_id)
        if user_id != user_id.strip():
            raise ValueError("profile IDs must not have surrounding whitespace")
        # Resolved once, so erase() reaches the real file after a chdir or through a link.
        self._path = (Path(directory) / ("webcam-v04-" + self._user + ".sqlite3")).resolve()
        self._enabled = False
        self._lock = RLock()
        if opted_in is True:
            self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._path.touch(mode=0o600, exist_ok=True)
            with self._open() as db:
                db.executescript(SCHEMA)
                self._consent = db.execute("SELECT id FROM consent").fetchone()
            self._enabled = True

    @contextmanager
    def _open(self):
        """Yield one transaction. Opening read-write also recovers an interrupted commit."""
        uri = self._path.as_uri() + "?mode=rw"
        with self._lock, closing(sqlite3.connect(uri, uri=True)) as db, db:
            if self._enabled and db.execute("SELECT id FROM consent").fetchone() != self._consent:
                self._enabled = False
                raise RuntimeError("profile was erased and recreated elsewhere")
            yield db

    def _stored(self):
        """Whether a complete profile exists. A crash during opt-in can leave an empty file."""
        if not self._path.exists():
            return False
        with self._open() as db:
            return db.execute("SELECT 1 FROM sqlite_master WHERE name='seen'").fetchone() is not None

    def _model(self, db, cutoff):
        rows = db.execute("SELECT end,raw,label FROM observations WHERE phase='train'")
        history = [Window(self._user, int(end // DAY), i, raw, label)
                   for i, (end, raw, label) in enumerate(rows)]
        # The existing five-minute POS arm selects ten pairs. Here each is 20s.
        return fit(history, participant=self._user, first_test_day=cutoff, minutes=5)

    def observe(self, start, end, bpm, quality):
        """Record in time order. Return display BPM or None on abstention."""
        raw = bpm if quality is True and _valid(bpm, 40, 180) else None
        if not self._enabled:
            return raw
        if not (_valid(start) and _valid(end) and abs(end - start - 20) < .001):
            raise ValueError("expected a 20-second UTC window")
        with self._open() as db:
            last = db.execute("SELECT max(end) FROM observations").fetchone()[0]
            if last is not None and end <= last:
                raise ValueError("observation times must increase")
            db.execute("INSERT INTO observations(start,end,raw,accepted) VALUES(?,?,?,?)",
                       (start, end, raw, int(raw is not None)))
            cutoff, active = db.execute("SELECT cutoff,active FROM state").fetchone()
            if active and raw is not None and start >= cutoff * DAY:
                return _correct(self._model(db, cutoff), raw)
            return raw

    def pair(self, reference_id, timestamp, bpm, source):
        """Consume once against the first observed end in (stamp, stamp+1.6]."""
        if not self._enabled:
            return False
        if not isinstance(source, str) or source.lower() not in ("manual", "watch", "csv", "relay"):
            raise ValueError("expected an independent manual or Watch reference")
        if not _valid(timestamp) or not _valid(bpm, 30, 240):
            return False
        with self._open() as db:
            # Collection starts with the first window. Keep no trace of earlier readings.
            first = db.execute("SELECT min(end) FROM observations").fetchone()[0]
            if first is None or timestamp + 1.6 < first:
                return False
            # Burn unmatched references too. Never retry a known label on new data.
            if not db.execute("INSERT OR IGNORE INTO seen VALUES(?,?)",
                              (_key(reference_id), timestamp)).rowcount:
                return False
            row = db.execute("""SELECT start,end,raw FROM observations
                WHERE end > ? AND end <= ? ORDER BY end LIMIT 1""",
                             (timestamp, timestamp + 1.6)).fetchone()
            if row is None:
                return False
            start, end, raw = row
            if start // DAY != end // DAY:
                return False
            if db.execute("""SELECT 1 FROM observations WHERE phase IS NOT NULL
                          AND end > ? AND end <= ? AND start < ? LIMIT 1""", (start, end + 20.001, end)).fetchone():
                return False
            cutoff, decision = db.execute("SELECT cutoff,decision FROM state").fetchone()
            if cutoff is not None and start < cutoff * DAY:
                return False
            phase = "train" if cutoff is None else "test"
            db.execute("UPDATE observations SET phase=?,label=? WHERE end=?",
                       (phase, bpm if raw is not None else None, end))
            if cutoff is None:
                if self._train_n(db) == TRAIN:
                    latest = db.execute("SELECT max(end) FROM observations").fetchone()[0]
                    db.execute("UPDATE state SET cutoff=?", (int(latest // DAY) + 1,))
            elif decision != "rollback":
                self._evaluate(db, cutoff, decision)
            return True

    @staticmethod
    def _train_n(db):
        return db.execute("SELECT count(raw) FROM observations WHERE phase='train'").fetchone()[0]

    @staticmethod
    def _test(db):
        return db.execute("""SELECT end,raw,label FROM observations
                             WHERE phase='test' ORDER BY end""").fetchall()

    def _evaluate(self, db, cutoff, decision):
        rows = self._test(db)
        usable = [row for row in rows if row[1] is not None]
        if decision == "pending":
            # A single prospective check. A failed check cannot turn into a pass.
            counts = Counter(e // DAY for e, _, _ in usable)
            if len(usable) < 20 or sum(n >= 5 for n in counts.values()) < 3:
                return
            model = self._model(db, cutoff)
            day_scores = (_scores([r for r in usable if r[0] // DAY == day], model)
                          for day in counts)
            if (len(usable) >= .8 * len(rows) and _wins(_scores(rows, model))
                    and all(s["corrected"]["mae"] <= s["raw"]["mae"] for s in day_scores)):
                db.execute("UPDATE state SET decision='eligible'")
                return
        else:
            model = self._model(db, cutoff)
            recent = _scores(usable[-10:], model)
            if (_wins(_scores(usable, model))
                    and len(usable) >= .8 * len(rows)
                    and recent["corrected"]["mae"] <= recent["raw"]["mae"]
                    and recent["corrected"]["large_errors"] <= recent["raw"]["large_errors"]
                    and sum(r[1] is not None for r in rows[-10:]) >= 8):
                return
        db.execute("UPDATE state SET decision='rollback',active=0")

    def report(self):
        mode, train, rows, model, eligible = "off", 0, [], None, False
        with self._lock:
            if self._stored():
                with self._open() as db:
                    cutoff, decision, active = db.execute("SELECT * FROM state").fetchone()
                    train = self._train_n(db)
                    rows = self._test(db)
                    if cutoff is not None:
                        model = self._model(db, cutoff)
                    if self._enabled:
                        eligible = decision == "eligible"
                        mode = "collecting" if cutoff is None else "shadow"
                        if decision != "pending":
                            mode = "active" if active else decision
        days = [e // DAY for e, raw, _ in rows if raw is not None]
        return dict(mode=mode, train_n=train, test_n=len(days), test_days=len(set(days)),
                    attempts=len(rows), yield_rate=len(days)/len(rows) if rows else None,
                    metrics=_scores(rows, model), eligible=eligible)

    def activate(self):
        if not self._enabled:
            return False
        with self._open() as db:
            return bool(db.execute("UPDATE state SET active=1 WHERE decision='eligible'").rowcount)

    def rollback(self):
        with self._lock:
            if self._stored():
                with self._open() as db:
                    db.execute("UPDATE state SET active=0,decision='rollback'")

    def erase(self):
        """Delete this profile's files and pause. Logical deletion, not forensic erasure."""
        with self._lock:
            self._enabled = False
            # The main file goes last, so an unfinished erase never looks complete.
            for suffix in ("-journal", "-wal", "-shm", ""):
                Path(str(self._path) + suffix).unlink(missing_ok=True)
