# Local webcam calibration experiment

Personal accuracy is unknown. It requires future, consented sessions with independent
references. Synthetic tests only check software behavior. The module uses the frozen
v0.4 output and quality decision, with no access to frames, weights or devices.

**Training is paused in the Mac app.** None of its Watch readings can be placed in one
window with certainty. See the [matching review](#mac-matching-review).

## Mac integration

Use Python 3.9+ and the standard library. Keep one instance per opaque local user
and setup. Serialize capture and imports. An account shared between people needs
distinct profiles. Stop using the old instance when consent changes.

```python
from calibration.personal import PersonalCalibration

profile = PersonalCalibration(private_directory, opaque_id, opted_in=explicit_consent)
display = profile.observe(start_utc, end_utc, frozen_bpm, accepted)
# Once the matching window is recorded, possibly hours later
consumed = profile.pair(stable_reference_id, measured_utc, reference_bpm, "watch")
report = profile.report()
```

- All times are UTC epoch seconds. Observe every 20-second rolling window in
  increasing end order. Use a boolean quality flag and original BPM or None.
  Record the camera summary before consulting labels. Keep the reference
  provider separate. Never feed a displayed estimate back as a label.
- Use only independently measured Watch or manual readings. The caller verifies
  provenance, clock synchronization, identity and consent. Accepted source tags
  are watch, manual, relay and csv. Use a stable string ID across imports and
  original measurement time, never arrival time. A tag alone cannot prove origin.
- Pass a reading only when its measurement time is bounded to one window and no copy
  of it has been used. The Mac app passes none today.
- Import chronologically, including camera abstentions. Submit once after a
  window exists. The first end strictly after the timestamp must be within
  1.6 seconds. A miss consumes the ID and timestamp. Replays, overlaps and
  UTC midnight crossings cannot contribute. A matched abstention counts as
  an attempt and consumes its window without retaining a label. Missing or
  invalid references (outside 30–240 BPM) are excluded. Yield is the usable
  fraction of disjoint matched validation attempts, undefined without attempts.
- Default consent is off. A paused instance can read a report and erase data.
  Use an owner-only, encrypted, unsynced directory outside Git. SQLite files
  are created mode 0600 and contain numeric windows, quality, paired values,
  timestamps, hashed IDs and decision state. This is sensitive local data.
  SQLite provides no application-level encryption here. Call erase() on
  withdrawal or at the agreed retention limit. This removes local profile
  files and disables the instance. Backups and external CSVs are separate.

## Prospective comparison

The tenth usable disjoint training pair locks the fit. Import training before
the next session. All observations through the latest already recorded UTC day
are excluded from testing. The existing baseline's five-minute POS setting
selects ten pairs, which here cover 200 seconds. The constant comparator is
the training reference median. Bias adds the training mean reference-minus-raw
residual. The candidate adds the same intercept plus a centered residual slope
with ridge penalty 400. Its total adjustment is limited to ±10 BPM and output
to 40–180 BPM. Quality rejection always returns None.

Report train_n, test_n, usable test_days, attempts and yield_rate alongside
MAE in BPM and counts of absolute errors ≥10 BPM for raw, bias, median and
corrected on the identical usable test pairs. All metrics are cumulative.
The following engineering criteria are provisional and give no statistical
or clinical guarantee.

1. Stay in shadow until at least 20 usable later pairs with five or more
   on each of at least three distinct later UTC dates. Evaluate once at
   this point. Require ≥80% yield, at least 1 BPM lower MAE than each
   comparator, no extra large errors versus any, and no day worse than raw
   by MAE. Failure locks rollback.
2. Only explicit activate() after eligibility enables display correction.
   Continue comparing against original raw. Roll back if cumulative yield
   or aggregate advantage fails, fewer than eight of the last ten attempts
   yield readings, or recent ten usable pairs worsen MAE or large error count
   versus raw. Drift without new references cannot be detected.
3. Manual rollback() also locks raw. Erase and use fresh dates for a new
   experiment. Do not replay a failed holdout to tune the rule.

Run `python3 -m unittest discover calibration` with synthetic inputs only.

## Mac matching review

Sprint 01, Watch pairing. Synthetic measurements, fixed clocks, storage in memory, no
fitting. **No Watch reading the app can receive today may train the profile.** Each
reading raises two separate questions.

| Question | What settles it | Typed | CSV and relay |
|---|---|---|---|
| **Reuse.** Was this measurement already counted? | The Watch's own time for it | No, only typing time | Yes, within a session |
| **Timing.** Which window was it measured in? | Earliest and latest possible times on the Mac clock that choose the same window | No | No |

**Claim and gap.** The profile only accepts windows that do not overlap. That looked
like enough to stop one measurement counting twice. It always refuses a copy within
18.4 s, which is 20 s less the 1.6 s tolerance. It cannot recognize a later copy, or
tell whether a time is right.

**Closest alternative.** Keep that rule and join on time. This is an as-of join, like
[pandas.merge_asof](https://pandas.pydata.org/docs/reference/api/pandas.merge_asof.html),
whose own example gives one GOOG quote to two trades. Both match on time. Neither
knows which measurement it holds.

**Decisive tests.**

1. *Reuse.* Relay one measurement, then type it 25 s later. Had the rule accepted only
   one, it would have been enough. It accepted both.
2. *Timing.* Find two histories that leave the Mac the same record. Had both belonged
   to one window, a timestamp would have been enough. They do not.

| Same record at the Mac | One history | The other | True times |
|---|---|---|---|
| Stamped 40.5 s, arrived 71.5 s | Delivered 31 s late | Watch clock 30 s slow, delivered in 1 s | 30 s apart |
| Stamped 70.5 s, arrived 71.5 s | Delivered in 1 s | Watch clock 10 s fast, delivered 11 s late | 10 s apart |

The second record is fresh, so no age limit separates its histories. Nor does the owner
confirming automatic clocks, because the record is the same either way. The clock trial
on `qxlsz/sprint-clock` (`experiments/clock/README.md` at 82e490f) showed the first case
for the relay line.

**What changed.** Before is 77ecb4a. "Compared" counts the pairs behind the error figures.

| One measurement, delivered as | Compared | Profile labels |
|---|---|---|
| Relay, typed 6 s later, CSV cut to whole seconds | 3 → 1 | 1 → 0 |
| Relay or CSV, and typed 25 s from it | 2 → 1 | 2 → 0 |
| Typed nine times, 25 s apart | 9 → 9 | 9 → 0 |
| CSV with 72 and 95 BPM at one time | 1 → 0 | 1 → 0 |

In the last case the profile had learned 95 BPM, or 72 if the dashboard was reset first.
Of 30 random sessions, the earlier code compared one Watch sample twice in 26 and mixed
typed readings into the sample errors in the other four. Neither happens now. Ten of the
12 tests in [test_pairing.py](../mac_app/test_pairing.py) fail on the earlier code.

**Decision.** Pause training. Keep pairs for comparison and export, marked provisional
with the reason. Ten labels lock a fit and none can be withdrawn, so the only remedy for
a wrong one is to erase the profile. The profile's own rules, its database and the relay
format are unchanged. No novelty is claimed.

**What would reopen training.** Both of these, for every reading.

- Bounds on its measurement time that choose one window. Windows end about a second
  apart, so wider bounds never qualify. Fixing a grid of windows that do not overlap
  before recording would allow far wider bounds. That is untested here.
- One identifier shared by every copy. Typed readings have neither, so they stay out.

**Limits.**

- Synthetic only. How often real Watch clocks jump, or people type one reading twice,
  is unknown.
- One displayed reading typed several times looks like several. Sessions with only
  typed readings still average them.
- Copies are recognized when times agree within a second, without comparing their BPM.
  A file cut to whole minutes would still be compared twice. If the Watch measures
  every second, a genuine neighbour can be skipped.
- Reset forgets earlier readings, so these checks cover one session.
- Labels saved by an earlier build have no recorded source. Erase that profile.
- Pairs from overlapping windows depend on each other, so their count is not a sample
  size. [Bland and Altman](https://eprints.whiterose.ac.uk/id/eprint/3411/1/Bland_2006_Agreement.pdf)
  (2007, author copy, pp. 2–3) note that independence is assumed by all types of
  statistical analyses.
