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
disk. `python3 -m calibration.residue` stores 100 synthetic labels in throwaway APFS
disk images, deletes them through the normal APIs, then searches each raw image. Three
runs gave the same counts. The last three rows test the
[prototype](#prototype-one-key-per-profile) below.

| Method | Labels readable before | After |
|---|---:|---:|
| `erase()` | 100 | 100 |
| Overwrite with [`secure_delete`](https://www.sqlite.org/pragma.html#pragma_secure_delete), then `erase()` | 100 | 99 |
| Encrypted image, then `erase()` | 0 | 0 |
| Prototype with its key kept elsewhere, then `withdraw()` | 0 | 0 |
| The same, but a copy of the key survives | 100 | 100 |
| Prototype with its key in a file on the same disk, then `withdraw()` | 100 | 100 |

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
  - A database file copied to another profile's name is accepted. The prototype
    refuses it.
- **Next decision.** Must withdrawn data be unrecoverable? The prototype below tests
  what that would take. Its [decision](#prototype-decision) replaces this one.

### Prototype: one key per profile

`calibration/encrypted.py` tests another way to withdraw: destroy a key instead of
chasing copies. It is not part of the app. Each profile gets a random key, which lives
in a separate key store that the caller passes in. Records are encrypted with
AES-256-GCM, and each one is tied to its profile and position. `withdraw()` destroys the
key, then deletes the files.

Everything here used synthetic numbers and a fake key store. No keychain was opened. The
library is the same `cryptography` version that the Mac app already ships. In a virtual
environment, run:

```sh
python3 -m pip install cryptography==51.0.1
python3 -m unittest calibration.test_encrypted
python3 -m calibration.residue
```

**The key decides the outcome.** After withdrawal the encrypted records were still on the
disk, but no label could be read. With a saved copy of the key, the same scan read all
100. Backups made before the withdrawal follow the same rule.

| What the backup holds | After `erase()` | After `withdraw()` |
|---|---|---|
| The profile folder | Readable | Unreadable |
| The profile folder and the key store | Readable | Readable |

The key and the file cannot be saved in one step, so a crash can leave one without the
other. The tests kill the process at each such point, and also move, copy and restore
files.

| Found at the next start | Likely cause | What the prototype does |
|---|---|---|
| A key but no file | Crash during opt-in, or a moved file | Reads as empty. Opting in reuses the key. |
| A file but no key | Crash during withdrawal, or a lost key | Raises, and never makes a new key for that file. `withdraw()` finishes the job. |
| A file that does not fit the key | Restored from before a reset, or copied from another profile | Raises and stores nothing. `withdraw()` deletes the file and the current key. |
| A locked key store | The user has not unlocked it | Raises and changes nothing, even on withdrawal |
| A half-written commit | Crash while saving | Loses only the record being written |

### Keychain and backup limits

A real key store would be the macOS Keychain. NIST accepts destroying a key as
sanitization only if every copy of the key can be destroyed and the data was never stored
in clear. It advises against relying on it when keys were backed up, unless their
handling is well understood
([SP 800-88r2, Secs. 3.2.2 and 3.2.3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-88r2.pdf)).
The points below come from Apple's pages. None was tested.

| Step | What Apple documents | What follows |
|---|---|---|
| Choosing a keychain | Apps get the older, file-based keychain [by default](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains). The newer one needs entitlements authorized by a provisioning profile. | The current app is ad hoc signed, so it is left with the older one. |
| Keeping the key on one Mac | "This device only" settings [need the newer keychain](https://developer.apple.com/documentation/security/ksecattraccessible). Items sync to iCloud [only if asked](https://developer.apple.com/documentation/security/ksecattrsynchronizable). | The current app cannot use those settings. Never turn syncing on. |
| Backup | Time Machine [can restore a deleted keychain file](https://support.apple.com/guide/keychain-access/delete-a-keychain-kyca2423/mac), and its password opens it. Since macOS 26.4 it [may also need a protected system file](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains#Backing-up-a-file-based-keychain). | The key can come back together with the data. |
| Restoring on the same Mac | "This device only" items [can be restored to the device that made the backup](https://developer.apple.com/documentation/security/restricting-keychain-item-accessibility). | Signing the app does not solve this by itself. |
| Staying out of backups | `WhenPasscodeSetThisDeviceOnly` is the only setting [described as not backed up](https://help.apple.com/pdf/security/en_US/apple-platform-security-guide.pdf) (p. 102). Turning off the password [deletes these items](https://developer.apple.com/documentation/security/ksecattraccessiblewhenpasscodesetthisdeviceonly). | This is the setting to test. The same guide says macOS does not use Data Protection directly for these guarantees (p. 101). |
| Deleting | [`SecItemDelete`](https://developer.apple.com/documentation/security/secitemdelete%28_%3A%29) deletes matching items. Its page does not mention older copies. | Say "key deleted", not "erased". |
| Updating the app | An ad hoc signature [is tied to one version of the code](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements), which can cause new keychain prompts. | Treat a refusal as a locked store, never as a missing key. |

### Prototype decision

- **Claim and gap.** Destroying a profile's key should make its leftover copies
  unreadable. That fails if any copy of the key survives, and nothing here shows that a
  Mac app can prevent it.
- **Prior work.** The idea is not new. In 1996
  [Boneh and Lipton](https://static.usenix.org/publications/library/proceedings/sec96/full_papers/boneh/boneh.txt)
  removed files from backup tapes by forgetting their keys. They met the same obstacle, a
  removed key that "can still be found in the backup version of the key-file", and solved
  it with a new master key at every backup. The Apple pages above describe no such step.
- **Closest alternative.** [SQLCipher](https://www.zetetic.net/sqlcipher/design/)
  encrypts a whole SQLite database with one key. The current store ran on it unchanged
  and passed 23 of its 24 tests. The other one expects a leftover copy to stay readable.
  In the disk test it matched the prototype, with 0 labels readable without the key and
  100 with it. Matching one label among 100,000 windows took about 1 ms, against 177 ms
  for the prototype, which has to decrypt every record.
- **Decisive test.** A single label readable without the key would have ended this idea.
  The disk test found none. It does notice leaks: when each value also went through a
  temporary file, it found 44 of 100.
- **Decision.** Keep `erase()`, and do not wire this in. If encryption is adopted later,
  use SQLCipher for storage with this prototype's rules for the key.
- **Limits.**
  - The fake key store shows how this code reacts, not how a keychain behaves.
  - Encrypting an existing profile later would not protect it. Its old blocks already
    hold the values in clear.
  - An older copy of the file, or one without its newest records, is accepted without
    warning.
  - Anyone with the file can see how many records it has and when it last changed, and
    can confirm a guessed profile ID.
  - Keys and values are in memory while in use, and the library
    [does not wipe them](https://cryptography.io/en/latest/limitations/).
  - Processes were killed, but power was never cut. In one-off stress runs, 300 random
    kills lost no confirmed record, and 150 withdrawals during nonstop writes left no
    file or key. The writer then stopped with an error.
  - The prototype stores windows only, without the consumed reading IDs or the decision
    state.
  - SQLCipher was tried once, with `sqlcipher3` 0.6.5, a fixed key and a temporary
    wrapper that is not in this repository. It was not tried in the packaged app, and
    the package was not audited.
  - The Apple pages above do not say what happens to a key when its app is deleted.
    Withdraw first.
- **Next decision, for the owner.** Will anyone else be enrolled, and must their
  withdrawn data then be out of the owner's own reach? If not, `erase()` with FileVault
  and the backup exclusion stays a reasonable choice. If so, the app first needs a
  signing identity and provisioning profile from Apple. Then test on a spare Mac whether
  Time Machine can bring back a deleted `WhenPasscodeSetThisDeviceOnly` key.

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

Run `python3 -m unittest discover calibration` with synthetic inputs only. The
prototype's tests are skipped if `cryptography` is not installed.
