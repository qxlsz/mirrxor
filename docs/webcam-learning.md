# Local webcam calibration experiment

Personal accuracy is unknown. It requires future, consented sessions with independent
references. Synthetic tests only check software behavior. The module uses the frozen
v0.4 output and quality decision, with no access to frames, weights or devices.

**Personalize is paused in the Mac app.** Nobody can opt in, nothing is stored and no saved
correction is used, because none of its Watch readings can be placed in one window with
certainty. Erase still works. A saved profile stays until its owner erases it. See the
[matching review](#mac-matching-review).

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

### In the Mac app

`mac_app/profile_ui.py` and `mac_app/app.py` follow this table. Opting in is only
possible while capture is stopped, and is off altogether while
[Personalize is paused](#mac-matching-review). Until then only Erase can act on a saved profile.

1. **Erase.** `erase_profile()` drops the enabled instance first, so nothing more is
   stored even if a deletion fails. It then stops capture, drops queued readings and
   session windows, and deletes the files. If a file is locked, the app says so and
   Erase can be repeated.
2. **Unreadable files.** If the report fails for any reason, the app offers to delete
   the files, and No is the default. If another copy of the app replaced the profile,
   that file is healthy, so the app shows it instead.
3. **Wording.** No dialog calls the deletion permanent. The settings text says that
   traces can remain on the disk and in backups.
4. **Location.** The folder stays in the home folder on the internal disk. A volume
   that `mount` lists as `noowners` ignores file ownership, so mode 0600 does not keep
   other accounts out.
5. **Time Machine.** Each opt-in runs `tmutil addexclusion` on the folder. An excluded
   database file loses its exclusion once a reset recreates it. The command took 1 to
   11 seconds, so it runs in the background, and a note appears if it fails. Profiles
   saved by earlier versions were never excluded. The README gives the command. Local
   snapshots [ignore exclusions](https://eclecticlight.co/2025/05/02/what-isnt-backed-up/)
   and [last 24 hours or longer](https://support.apple.com/en-us/102154).
6. **Builds.** `Build.command` runs `calibration.test_consent`. Replace every older
   copy of the app, since old builds do not check for an erased profile.

Stopping capture before opt-in was not enough to keep earlier windows out. If the
clock was set back between captures, the app stored the last window of the previous
capture again, even one from before consent. It now stores only windows that the
session has just added.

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

- **Closest alternative.** For deletion, overwriting first, measured above and
  rejected. For the Mac app, offering Erase only after a `sqlite3.DatabaseError`, as
  this brief first proposed.
- **Decisive test.** `calibration/test_consent.py` kills a process inside its own
  commit, which leaves a real [hot journal](https://www.sqlite.org/atomiccommit.html),
  then requires a paused instance to read the report and erase every file. The
  earlier code failed. In 400 random kills during nonstop writes, 103 left a hot
  journal, and each one made the paused report raise. After the fix, 80 of 400 did
  and none raised. At one write per second this is rare, but the Mac dialog then
  offered neither Erase nor opt-in.

  For the app, the real dialogs were pressed on synthetic profiles in four versions.
  The table counts profiles that could not be erased from the app.

  | Version | Crash during a commit | Damaged file |
  |---|---:|---:|
  | Before these changes | 56 of 56 | 4,210 of 10,000 |
  | This module with the old dialogs | 0 of 56 | 4,105 of 10,000 |
  | Erase only after a `sqlite3.DatabaseError` | 0 of 56 | 43 of 10,000 |
  | Current | 0 of 56 | 0 of 10,000 |

  Damaged files can also raise `ValueError`, `TypeError` or `AttributeError`.
  `mac_app.test_app.ProfileUI` keeps a crash, a scrambled file and a lost row as
  regression tests.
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
  - The Mac app ran from source in real, offscreen Qt. It was not rebuilt, so existing
    copies still behave the old way.
  - Damage was random bytes, blank or scrambled blocks, and truncation of a 72 KB file.
  - A profile that another process keeps locked for over five seconds is also reported
    as unreadable.
  - The Time Machine exclusion was read back with `tmutil`, not tested with a backup.
    Backups made before the exclusion keep their copies.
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
  Either way, rebuild the app and replace every older copy first.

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

**The pause covers all of Personalize.** Holding back labels still let people opt in, so
the app would have kept storing windows that no reading can label. Opting in, storing and
saved corrections are now off too, through `PAUSED` in `mac_app/profile_ui.py`.

- *Closest alternative.* Leave opting in open for anyone who wants the summaries. That
  stores sensitive data with no use for it yet.
- *Decisive test.* `ProfileUI.test_pause_leaves_a_saved_profile_alone` takes a profile whose
  correction was switched on through every button, a session with relayed, typed and CSV
  readings, reset and close. Its files must stay identical, down to their modification
  times, until the owner confirms Erase.
- *Limits.* Opening Personalize after a crash can still finish an interrupted write, which
  changes the file but not what was last saved. Older copies of the app are not paused.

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
