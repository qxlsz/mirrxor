# Watch trace contract, version 2

Ready for one signed device bench, not for the live apps. Its labels are not ready for a pulse that keeps changing.

Every Watch reading carries what a comparison has to know: which run of which clock timed it, which reading it is,
whether the Watch's own sensor made it, whether a workout was running, and when it was measured. The rules that judge it
come from the earlier trials. This adds only more reasons to refuse. What was tested, and how it went, is in the
[clock brief](../README.md#one-format-for-both-halves).

## The line

What the phone sends the Mac for one reading. On the wire it is one line, without spaces, with the fields in this order.
Any other spelling is refused. [wire.py](wire.py) holds the exact ranges.

```json
{
 "v": 2,
 "phone_clock_run_id": "2fcf134d-5bd5-4495-b7c6-13afebb92ccc",
 "sent_us": 78020000,
 "wall_unix_us": 1767323093020000,
 "heard": {"mac_clock_run_id": "39c3a9cf-ccec-4198-a97b-b2f4ae30ce76", "sent_us": 44025000, "got_us": 74030000},
 "relay": {
  "got_us": 78020000,
  "message": {
   "v": 2,
   "watch_clock_run_id": "ae3141f4-3085-40e2-b931-2823a92bd82c",
   "kind": "sample",
   "sent_us": 68000000,
   "wall_unix_us": 1767323093000000,
   "heard": {"phone_clock_run_id": "2fcf134d-5bd5-4495-b7c6-13afebb92ccc", "sent_us": 74020000, "got_us": 64040000},
   "sample": {
    "number": 8,
    "previous_sample_id": "48a3f6ff-6c27-4985-8ca3-9c3d60a0f58d",
    "sample_id": "a407c553-16c7-4f33-9184-6f9389eb7ae5",
    "at_unix_us": 1767323092000000,
    "workout_mode": true,
    "source_provenance": "eligible",
    "mbpm": 71200
   }
  }
 }
}
```

| Field | Rule |
|---|---|
| `..._clock_run_id` | Random UUID, version 4, lower case. Drawn together with the start of that elapsed clock and never stored. The Watch's starts with each walk, the phone's with each pairing, the Mac's with each trace |
| `heard` | The last reply, with the clock it came from and when it arrived. Absent before the first |
| `kind` | `hello`, `begin`, `check`, `sample` or `end`. All of them carry clock evidence, so the phone passes on every one |
| `sample_id` | Random UUID, version 4. Sending a reading again repeats its whole stamp and takes new send times |
| `number`, `previous_sample_id` | Counts from 1 in each run, and the ID given just before it. Number 1 has none before it |
| `source_provenance` | `eligible`, `unknown` or `excluded`. Only an eligible reading has `mbpm` |
| `workout_mode` | True while the workout session runs |

What changes on each hop. The link, its pin, the token and `OK` stay as they are.

| Hop | Today | Contract |
|---|---|---|
| Watch to phone | `{"id":…,"kind":…,"date":…,"bpm":…}` | The `message` above, at most 485 bytes |
| Phone to Watch | One byte, 1 or 0 | `{"v":2,"phone_clock_run_id":…,"sent_us":…}`, or nothing if refused |
| Phone to Mac, a reading | `{"timestamp_utc":…,"bpm":…}` | The line above, at most 759 bytes |
| Phone to Mac, every 5 s | `PING` | The same line without `relay` |
| Mac to phone | `PONG` to a ping, nothing to a reading | `{"v":2,"mac_clock_run_id":…,"sent_us":…}` to every line |

Desk readings come from the phone's Health store, so no Watch clock can vouch for them. They travel in `desk` instead of `relay`:

```json
{
 "v": 2,
 "phone_clock_run_id": "2fcf134d-5bd5-4495-b7c6-13afebb92ccc",
 "sent_us": 61000000,
 "wall_unix_us": 1767323076000000,
 "desk": {
  "sample_id": "0c7cb298-dda3-4e01-b31a-b4778b016aae",
  "at_unix_us": 1767323045000000,
  "workout_mode": false,
  "source_provenance": "unknown"
 }
}
```

## The file

Schema 2 is the app's trace from 5ba3b0e with three additions at the top and two in each row. Nothing old changes.

```diff
- "schema_version": 1
+ "schema_version": 2
+ "watch_lines": {"taken": 540, "malformed": 0, "version": 0, "epoch": 0}
+ "watch_samples": [one entry for every reading that arrived]
+ "watch_steady_gate_meta": {as in 2d04dd0}
  "windows": [{
    "start_s", "end_s", "status", "reasons", "quality", "camera_bpm", "watch", "green_ac_10hz" as before
+   "watch_readings": {"status": "complete", "sample_ids": [the readings measured in this window]}
+   "watch_steady_gate": {as in 2d04dd0}
  }]
```

One entry of `watch_samples`:

```json
{
 "sample_id": "a407c553-16c7-4f33-9184-6f9389eb7ae5",
 "previous_sample_id": "48a3f6ff-6c27-4985-8ca3-9c3d60a0f58d",
 "number": 8,
 "watch_clock_run_id": "ae3141f4-3085-40e2-b931-2823a92bd82c",
 "workout_mode": true,
 "source_provenance": "eligible",
 "bpm": 71.2,
 "clock_bound_ms": [46970, 47030],
 "clock_status": "ok",
 "received_ms": 48025
}
```

- **`clock_bound_ms`** is the earliest and latest moment the reading can have been measured, on the same axis as `start_s`.
  It is null unless `clock_status` is `ok`. The other answers are `stepped`, `unanswered` and `epoch` from the
  [two-hop rule](../bridge/bounds.py), `repeated` when a run gave an ID or a number twice, and `no_watch_clock` for desk
  readings. `stepped` also covers a date that an earlier run of the Watch may already have shown.
- **`watch_readings.status`** is `complete` only if no reading can be missing. For that, the reading after the one that closes
  the window has to have arrived as well, and no reading without a time may fit into it. Otherwise it is `waiting`,
  `unsure`, `gap` or `broken`, as in [clockmatch.py](../clockmatch.py), and the list is empty.
- **`watch_steady_gate.status`** keeps its six tags. Every row gets exactly one.

| Tag | In this file it means |
|---|---|
| `steady_provisional` | The only one with a `label_bpm`. The label is provisional |
| `withheld_unverified_source` | A reading from another or an unknown sensor, or from outside a workout, may lie in the stretch the gate looks at |
| `withheld_stale_clock` | A reading there has no time, or one that is over 1 s uncertain |
| `withheld_insufficient_context` | No readings before or after |
| `withheld_sparse_cadence` | Too few readings, or over 12 s between two |
| `withheld_transient_hr` | The pulse moved |

`contract.check(trace)` refuses a file that breaks a rule, and works every tag and label out again from the listed
readings. The file holds no date and no phone or Mac ID.

## What the sender must get right

The Mac catches most mistakes, but not all of them.

1. **One run, one ID.** A workout that watchOS [hands back after a
   crash](https://developer.apple.com/documentation/healthkit/hkhealthstore/recoveractiveworkoutsession(completion:)) goes on under a
   new ID, because its clock starts again.
2. **Stamp first.** `sample_id`, `number` and `previous_sample_id` are drawn together at the top of the callback, before any check can
   drop the reading. The count goes on even if the message then fails.
3. **Send every stamped reading.** One that fails a check goes out as `unknown` or `excluded`, without its BPM.
   A reading the app hides cannot be noticed by anyone.
4. **Keep the order.** Hand readings over as they were measured. A late one is noticed when it arrives. If it gets lost as
   well, nothing shows that a window lacks it.
5. **Nothing from before.** A new run sends no reading from before it began. The Mac refuses one if it knows the run before.
6. **Say `eligible` only when the [source check at 69dcbce](https://github.com/qxlsz/mirrxor/blob/69dcbce/watch_reference/Reference.swift) does.**
7. **Lower case.** Swift prints a UUID [in capitals](https://developer.apple.com/documentation/foundation/uuid/uuidstring), and the Mac refuses those.

## Changes needed in WatchReference

Lines are those of `watch_reference` on this branch.

| Where | Today | Contract |
|---|---|---|
| `project.pbxproj:162` in `WatchReference.xcodeproj` | The Watch target compiles `WorkoutWire.swift` and `IndoorWalk.swift` only | Add the clock, the line and the source check |
| `Watch/IndoorWalk.swift:61` | `UUID()` names the walk | Also starts the clock, as `SessionClock` does in [TimedWire.swift](../bridge/TimedWire.swift) |
| `Watch/IndoorWalk.swift:144-148, 156-159` | The first message that fails ends the walk, and with it the pairing | Go on until 15 s pass without a reply. The file allows for lost readings, but only if the walk survives them |
| `Watch/IndoorWalk.swift:190-193` | Late, older and invalid readings return without a trace | Stamp first, then send with or without a BPM |
| `Watch/IndoorWalk.swift:187-189` | Latest value of the live statistics. They [name no source](https://developer.apple.com/documentation/healthkit/hkstatistics/sources) unless asked to separate them, and two quick readings become one | Every sample itself, from a query for this walk, through the check at 69dcbce. **Until then every reading is `unknown` and no window gets a label** |
| `Watch/IndoorWalk.swift:149-152` | The reply is the byte 1, read on the main thread | Read `got_us` first, then keep the reply's clock and time as `heard`. An empty reply means refused |
| `WorkoutWire.swift:4-19` | `id`, `kind`, `date`, `bpm` | The Watch message above. The 512-byte limit can stay |
| `WorkoutWire.swift:46` | One walk per pairing | Let a new run in after a relaunch. Later than 15 s after the last contact it still needs a new pairing |
| `WorkoutWire.swift:55-64` | Passes on newer readings under 15 s old, as date and BPM | Passes on every message of the walk, unchanged |
| `PhoneBridge.swift:20-21` | Waits for the main thread, then answers with one byte | Read `got_us` before that, and answer with the reply above |
| `Relay.swift:105,117` | `PING` and a `PONG` of fixed length | A line without news every 5 s, and a reply that ends at a newline |
| `Relay.swift:149-150` | Skips desk readings that are not from a Watch | Sends them as `desk`, without their BPM |

## Changes needed in the Mac app

Lines are those of `mac_app` at 5ba3b0e.

| Where | Today | Contract |
|---|---|---|
| `watch_relay.py:136` | Reads up to 256 bytes | 1,025, and this Mac's clock right after |
| `watch_relay.py:139-142` | `PONG`. The first odd line ends the session | A `mac_reply` to every line. An odd one is counted and skipped |
| `watch_relay.py`, `Receiver` | Evidence ends with the connection | One `contract.Receiver` per trace, across pairings |
| `app.py:283` | Reads the wall-clock offset at every Start | Also log uptime and continuous time together every second, as `clockmatch.mac_now` reads them, both counted from the start of the trace. Lines are stamped with the second |
| `app.py:308` | Stop closes the link at once | Keep it for another 40 s. The gate needs what follows a window |
| `app.py:538` | Polls dates and BPM for the live pairs | The same two values from `at_unix_us` and `mbpm`, so live pairs go on as before |
| `session.py:58-62` | Rows move to the wall clock, by an offset that can differ after a pause | Keep every row's camera time too, and count `start_s` on that. `Receiver.trace` refuses rows that left the camera's clock |
| `comparison.py:48` | Schema 1 | `Receiver.trace`, then `contract.check` before the preview |
| `test_comparison.py` | Looks for `2027-` anywhere in the file | A random ID can contain it. Look at the other values only |

An hour of rows grows from 0.7 to 4.7 MB, or from 14 to 18 MB with the green signal. Making the file takes about a second,
and checking it under half a second.

The [privacy audit](https://github.com/qxlsz/mirrxor/blob/a823745/docs/mac-camera-preflight.md#trace-privacy-audit) holds back every
copy of a trace until its finding B2 is fixed, and research copies until D3 is. That stands. Schema 2 settles D4, because
every rejected reading is listed. But random IDs are not from a fixed list (A1), and the same session no longer gives
the same bytes twice (A3), so the audit has to be adapted and run again.

## Before it goes live

One signed session on one Watch, iPhone and Mac, as the [clock brief](../README.md#next-decision) already proposes. For this
format it also has to show:

1. **Every reading arrives once with a source.** Compare the query's samples with the live values. Look at what device, source
   and sensor location say, and at the delay. **This one can stop the plan.** A Series 12 [writes to Health every
   30 s](../../../docs/wearables.md#what-the-sources-say). Six values at a time are fine for a file made afterwards. A single one is
   too sparse for any label.
2. **A strap is told apart.** Pair one with the Watch for five minutes. Its readings must come as `excluded` or `unknown`.
3. **A restart brings a new ID.** Quit and relaunch each app once, the Watch app in the middle of a walk.
4. **The round trips fit.** Every bound under 1 s for labels, and under 100 ms wherever a time is used for calibration.

Until then the live pairing, the profile and every tolerance stay as they are.
