# Local webcam calibration experiment

Personal accuracy is unknown. It requires future, consented sessions with independent
references. Synthetic tests only check software behavior. The module uses the frozen
v0.4 output and quality decision, with no access to frames, weights or devices.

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
