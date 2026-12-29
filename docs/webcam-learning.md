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
  1.6 seconds. A miss consumes the ID and timestamp. A reading from before the
  first stored window leaves no trace. Replays, overlaps and
  UTC midnight crossings cannot contribute. A matched abstention counts as
  an attempt and consumes its window without retaining a label. Missing or
  invalid references (outside 30–240 BPM) are excluded. Yield is the usable
  fraction of disjoint matched validation attempts, undefined without attempts.
- Default consent is off. A paused instance can read a report and erase data.
  Profile IDs with surrounding whitespace are refused.
  Use an owner-only, encrypted, unsynced directory outside Git. SQLite files
  are created mode 0600 and contain numeric windows, quality, paired values,
  timestamps, hashed IDs and decision state. This is sensitive local data.
  SQLite provides no application-level encryption here. Call erase() on
  withdrawal or at the agreed retention limit. This removes local profile
  files and disables the instance. Backups and external CSVs are separate.

## Consent, reset and deletion

| Event | The app must | Result |
|---|---|---|
| Pause | Stop capture and drop the enabled instance | Data stays. A paused instance stores nothing new, though reading its report can finish crash recovery. |
| Withdraw | Stop capture, drop queued readings and windows, call `erase()` | The database and its `-journal`, `-wal` and `-shm` files are deleted. |
| Reset | Withdraw, ask again, then open a new instance | Nothing carries over. Instances opened before the erase cannot store anything. Their next write raises, so drop them. |
| Restart | Open paused and ask before opting in | An interrupted write rolls back to the last complete one. |

### Changes for the Mac app

These apply to `mac_app/profile_ui.py` on `qxlsz/pulse-mac`. Keep the current rule
that opting in is only possible while capture is stopped, so that no stored window
starts before consent.

1. Add this function. In `settings()`, call it in place of the three lines that
   follow the "Erase local data" question.

   ```python
   def erase_profile(ui, profile):
       ui.profile = None
       ui.active = False
       ui.reset()  # Stops capture and drops queued readings and session windows.
       try:
           profile.erase()
           ui.note = "Local profile deleted. Backups, snapshots and exports are separate."
       except OSError:
           ui.note = "Some profile files remain. Unlock them in Finder, then erase again."
   ```

2. Replace the line `r = profile.report()` with this, at the same indentation, and
   import `sqlite3`. Today a damaged file raises there and the dialog with the Erase
   button never opens.

   ```python
   try:
       r = profile.report()
   except sqlite3.DatabaseError:
       if QMessageBox.question(ui, "Saved profile unreadable", "Delete its local files?",
               QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
           erase_profile(ui, profile)
       return
   ```

3. Change "Permanently delete the local profile" to "Delete the local profile files".
   Deletion is only logical, as shown below.
4. Keep the profile folder on the internal disk. A volume that `mount` lists as
   `noowners` ignores file ownership, so mode 0600 does not keep other accounts out.
5. After the first opt-in, exclude the folder from Time Machine with
   `tmutil addexclusion "$HOME/Library/Application Support/MirrXor Pulse"`.
   Excluding the database file alone stops working once a reset recreates it.
   Local snapshots [ignore exclusions](https://eclecticlight.co/2025/05/02/what-isnt-backed-up/)
   and [last 24 hours or longer](https://support.apple.com/en-us/102154).
6. Add `calibration.test_consent` to the test line in `Build.command`. Replace every
   older copy of the app, since old builds do not check for an erased profile.

### Deletion is logical, not forensic

After `erase()` no app finds the profile by name, but the values can stay on the
disk. `python3 -m calibration.residue` stores 100 synthetic labels through the normal
API in throwaway APFS disk images, erases, then searches each raw image. Three runs
gave the same counts.

| Method | Labels readable before | After |
|---|---:|---:|
| `erase()` | 100 | 100 |
| Overwrite with [`secure_delete`](https://www.sqlite.org/pragma.html#pragma_secure_delete), then `erase()` | 100 | 99 |
| Encrypted image, then `erase()` | 0 | 0 |

Overwriting fails because each commit first copies old pages into a rollback
journal, and SQLite deletes that file without clearing it. In a separate control
with journals kept in memory, overwriting brought the count to 0. An overwrite step
would promise more than it delivers, so there is none.

Encryption is what protects leftover blocks. Destroying the key is a recognized
sanitization method ([NIST SP 800-88r2](https://csrc.nist.gov/glossary/term/cryptographic_erase)),
and [macOS deletes an internal volume's key along with the volume](https://support.apple.com/guide/security/volume-encryption-with-filevault-sec4c6dc1b6e/web).
FileVault protects the blocks from anyone without the login or recovery key. What
stays readable on an unlocked Mac was not tested.

### Evidence, limits and next decision

- **Closest alternative.** Overwriting before deletion, measured above and rejected.
- **Decisive test.** `calibration/test_consent.py` kills a process inside its own
  commit, which leaves a real [hot journal](https://www.sqlite.org/atomiccommit.html),
  then requires a paused instance to read the report and erase every file. The
  earlier code failed. In 400 random kills during nonstop writes, 103 left a hot
  journal, and each one made the paused report raise. After the fix, 80 of 400 did
  and none raised. At one write per second this is rare, but the Mac dialog then
  offered neither Erase nor opt-in.
- **Also reproduced and fixed.**
  - A crash during the first opt-in made the paused report raise.
  - An instance from before an erase could read, write, activate or roll back the
    next profile.
  - Importing an old Watch CSV stored reading times from before opt-in, and brought
    them back after a reset.
  - IDs that differ only in surrounding whitespace shared one profile.
  - `erase()` missed a linked file, or a relative folder after a directory change,
    without an error.
  - An erase stopped partway could delete the database but leave its journal, which
    the report then no longer showed.
- **Already correct.** Erasing one profile leaves another profile and its sidecars
  byte-identical. Pausing changes no file. Sidecars are mode 0600. Erasing during
  another process's write leaves nothing behind.
- **Limits.**
  - Processes were killed, but power was never cut. If `erase()` may have been
    interrupted, call it again.
  - Disk images are not an SSD, which may keep or discard more.
  - The Mac dialog code ran with stubbed widgets, not in the built app.
  - The module has no clock. It stores a window that starts before consent if given
    one, and cannot recognize erased windows that are submitted again.
  - A reading taken during a later pause still leaves its time and hashed ID when
    imported, because consumed misses are what block retries.
  - Pausing one copy of the app does not pause another.
  - A database file copied to another profile's name is accepted.
- **Next decision.** Must withdrawn data be unrecoverable? If so, encrypt each profile
  with its own key and destroy the key on erase, which needs a macOS Keychain step
  outside this module. Logical deletion is a reasonable choice while the only
  participant is the owner of a FileVault Mac. Settle this before storing anyone else.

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
