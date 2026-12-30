# Matching Watch readings to Mac windows · Sprint 01, trial 7

**The current Watch line cannot be matched safely. Add clock evidence to it.** With
only `timestamp_utc` and `bpm`, two different histories can look identical to the Mac
while the readings belong to different windows. A reference matcher that reads a timed
line made no wrong labels in 1,800 simulated sessions, and stays silent when it cannot
be sure. It missed one locked gate, so use it as an offline audit until the real round
trip is measured. Everything here is synthetic. No Watch, phone or camera was involved.
A [follow-up](#two-hops-through-the-iphone) carries the timed line through the iPhone,
[another](#when-a-clock-starts-again) recovers from clocks that start again, and a
[third](#one-format-for-both-halves) joins them with the steady gate in one line and file format.

## Decisive test

`twins()` in [synthetic.py](synthetic.py) builds the pair the [locked plan](PLAN.md)
asked for. In one history the Watch clock steps back 30 s during a pause. In the other
HealthKit hands the later readings over 30 s late. Every value today's receiver could
record is equal, down to arrival times, yet 12 of 26 readings belong to different
windows. A matcher reading only that line must answer both alike, so it is wrong on one
or silent on both. All four current-line matchers were wrong on one.

The timed line differs in a single field, the Watch wall clock read when the app
receives the reading. With it the reference labels all three windows correctly in the
late history. In the stepped history it labels one and refuses the two affected.

This is the practical form of a proven limit. One-way messages bound a clock offset on
one side only. Traffic both ways narrows it to an interval proportional to the round
trip ([Freris, Graham and Kumar 2011](https://doi.org/10.1109/TAC.2010.2089210), Theorem 2,
[readable copy](https://cs.nyu.edu/~apanda/classes/sp25/papers/time-sync-limits.pdf)).

## Comparison

Share of labelled 30 s windows whose set of readings is wrong. Two hundred 20-minute
sessions per row. The last column compares the reference's yield with the most any
method could label without guessing.

| Scenario | Wall, closest baseline | Mac-only fixes | Midpoint | **Interval** | Interval yield / ceiling |
|---|---:|---:|---:|---:|---:|
| Steady | 1.5% | 1.4% | 0.6% | **0** | 96.8% / 98.3% |
| Mac wall clock jumps | 32.9% | 1.6% | 0.5% | **0** | 96.8% / 98.2% |
| Watch wall clock jumps | 36.4% | 36.5% | 2.7% | **0** | 97.0% / 98.3% |
| Repeated lines and readings | 1.5% | 1.7% | 0.6% | **0** | 97.3% / 98.5% |
| Lag and suspensions | 6.2% | 6.4% | 3.0% | **0** | 96.2% / 98.2% |
| Mac sleep | 1.9% | 2.0% | 0.6% | **0** | 96.8% / 98.4% |
| Reconnects, one app restart | 10.0% | 10.0% | 3.0% | **0** | 96.8% / 98.2% |
| One direction 0.3–1.5 s slower | 1.6% | 1.7% | 15.0% | **0** | **71.1%** / 72.1% |
| All together | 56.4% | 44.3% | 21.4% | **0** | 70.9% / 73.3% |

- **Wall** joins Watch UTC to the Mac wall clock saved at each window edge, with
  repeat, lag and window-length checks.
- **Mac-only fixes** also reads today's line. It carries one wall-clock anchor on the Mac
  clock that counts sleep. That cures Mac jumps and does nothing for Watch jumps.
- **Midpoint** reads the timed line with the [NTP offset
  formula](https://www.rfc-editor.org/rfc/rfc5905.html#section-8), the approach behind
  [Lab Streaming Layer](https://labstreaminglayer.readthedocs.io/info/time_synchronization.html).
  It assumes equal delay each way, which a slow relay breaks.
- **Interval** is [clockmatch.py](clockmatch.py). It bounds each reading's time, labels
  a window only when every bound clears both edges, and otherwise says why not.

The two current-line baselines shown were off by up to 50 BPM on an invented heart-rate
curve, so treat that size as illustrative. In steady conditions the worst was 3.2 BPM,
but nothing in the current line reveals when conditions stop being steady.

## Locked gates

| Gate | Result |
|---|---|
| 1 Safety | **Pass.** 0 wrong of 58,800 labelled windows. Sessions are the independent unit, so 0 of 1,800 puts the simulated rate below about 0.2% per session at 95% confidence |
| 2 Yield | **Fail in one scenario.** 71.1% against the 80% gate with one slow direction. Every other scenario passed. The ceiling there is 72.1%, so the gate was set above what is possible |
| 3 Finality | **Pass.** 0 changes in 64,959 rechecks as later lines arrived |
| 4 Need | **Pass.** The decisive pair exists and the closest baseline mislabelled 1,868 windows under Watch jumps |
| 5 Power | **Pass.** Removing any one guard caused wrong or changing labels |

Yield follows the shortest round trip in a session. It was 97% below 0.1 s, 83% from
0.1 to 0.5 s and 64–74% above that.

## What the line must add

| Message | Fields | Why |
|---|---|---|
| App opens | run ID, Watch elapsed and wall clocks read together | Starts one elapsed clock per launch |
| Reading | today's two fields, run ID, number, both Watch clocks read together when the app receives it | Exposes steps, repeats, gaps and lag |
| Ping | elapsed send time, plus the Mac time from the last reply and when it arrived | Supplies the second bound |
| Clock change | both Watch clocks again on [NSSystemClockDidChange](https://developer.apple.com/documentation/foundation/nsnotification/name-swift.struct/nssystemclockdidchange) | Closes the blind spot below |

[loopback.py](loopback.py) runs both ends over a real local socket with this Mac's
clocks, including Watch steps, a dropped link and resends. Eight runs labelled 36 of 40
windows with none wrong. A reading line takes 147 bytes, inside the receiver's 256.

**Choose clocks that count sleep.**

- **Watch** Use Swift's [ContinuousClock](https://developer.apple.com/documentation/swift/continuousclock)
  measured from app launch. App Store rules [bar sending boot-relative time off the
  device](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons)
  and allow elapsed time between events in the app.
- **Mac arrivals** Use `CLOCK_MONOTONIC_RAW`, which is
  [`mach_continuous_time`](https://github.com/apple-oss-distributions/Libc/blob/main/gen/clock_gettime.c)
  and [advances during sleep](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/mach_time.h).
- **Mac windows** Use `CLOCK_UPTIME_RAW`, the same clock as [host
  time](https://developer.apple.com/documentation/coremedia/cmclockgethosttimeclock())
  on macOS. It stops in sleep, so log both clocks together every second. Convert camera
  frame times first if the capture session runs on [another
  clock](https://developer.apple.com/documentation/avfoundation/avcapturesession/synchronizationclock).
- **Avoid `time.monotonic()`.** Before Python 3.10 it [starts from zero in every
  process](https://docs.python.org/3/whatsnew/changelog.html) (bpo-37205). Confirmed
  here on 3.9.6, where it cannot be compared with camera host time.

## Limitations

- **The Watch may not reach this receiver.** [Apple blocks raw TCP and TLS sockets for
  ordinary watchOS apps](https://developer.apple.com/documentation/technotes/tn3135-low-level-networking-on-watchos),
  and the simulator hides it. A phone relay or HTTPS adds delay, which costs yield. The
  follow-up below takes the phone route.
- **HealthKit is assumed, not observed.** Readings carry only a [wall-clock
  date](https://developer.apple.com/documentation/healthkit/hksample/startdate). The
  5 s spacing is a [published nominal rate](https://pmc.ncbi.nlm.nih.gov/articles/PMC6226089/).
  Hand-over delays are invented. This Mac has not slept since boot, so sleep behaviour
  comes from Apple's source, not observation.
- **The Watch's own averaging is not covered.** A correctly placed reading may describe
  earlier heartbeats. A brief search found no published lag. Do not use it to time beats.
- **Broken assumptions mostly silence it.** From [stress.py](stress.py), 40 sessions each:

| Broken assumption | Labelled | Wrong |
|---|---:|---:|
| Watch clock stops in sleep, or runs 0.2% fast | 0 of 3,088 | 0 |
| Suspended readings arrive in random order | 1,214 of 1,541 | 0 |
| The same, with every other fault at once | 554 of 997 | 1 |
| Watch clock steps and returns between two readings, 15% of the time | 341 of 1,544 | 5 |
| The same, with a clock pair sent at each change | 1,492 of 1,544 | 0 |

## Recommendation and handoff

1. **Settle the transport first.** Confirm on a real Watch that lines reach the Mac.
2. **Change both ends together.** Today's receiver ends the session on any extra field,
   keeps no arrival time and is single-use, so evidence must outlive a reconnect.
   This trial changed nothing outside its own folder.
3. **Bench-test before any recording.** Log only the clock fields and pings for 30
   minutes. Report the shortest round trip, clock steps, hand-over delay and order.
4. **Promote to live labels only if the shortest round trip stays below 0.5 s.** Treat
   any label made from the current line as provisional and record its rule.

## Two hops through the iPhone

Follow-up to this trial. [Locked plan, amendments and the failed first scoring](PLAN.md#two-hop-follow-up).

**The timed line survives both hops in simulation, but the design is not adopted.** Its first
version put one reading in 263,676 at the wrong time and was rejected. The corrected rule made
no wrong time on fresh seeds, yet a simpler rival timed more readings in one scenario. No
delay here was measured on a device, so every time and label stays provisional.

### Decision record

The first five points were committed in 6973e9a before any two-hop code. Only the name "held
echo" was added since.

- **Claim and gap.** The timed line above assumed one link. [Ordinary watchOS apps cannot
  open one](https://developer.apple.com/documentation/technotes/tn3135-low-level-networking-on-watchos),
  so a reading crosses Watch Connectivity to the iPhone, then pinned TLS to the Mac. That adds
  a third clock and an unmeasured wait inside the phone. Untested is whether the Mac can still
  time a reading to the 100 ms [already set for calibration](../../docs/experiment-sequence.json),
  and whether a Watch clock 100 ms ahead or an overtaken start breaks it.
- **Closest alternative.** A phone that adds no clock and answers the Watch only after the
  Mac has answered it, called held echo below. For the estimate itself, NTP's [root
  distance](https://www.rfc-editor.org/rfc/rfc5905.html#section-11.2.3) already adds half the
  round trip per hop as the largest error, and PTP [transparent
  clocks](https://www.rfc-editor.org/rfc/rfc9760.html#section-3) already measure time spent
  inside a relay. No novelty is claimed.
- **Value.** A pass gives one device session a format that measures each hop and each clock
  offset. A failure means no Watch reading may be used for calibration over this path.
- **Decisive test.** Two pairs of histories with identical bytes and different truth, then
  simulated sessions scored for wrong times, safe refusals and lost availability.
- **Bounds.** Synthetic inputs and public sources. Live sessions, pairing and their
  tolerances are not touched. Every label stays provisional.
- **Outcome.** Gates 1, 2 and 4 to 8 pass on fresh seeds. Gate 3 fails in part, so by its own
  rule held echo is preferred over the phone's clock for timing. The [restart
  follow-up](#when-a-clock-starts-again) has since lifted that preference.

### What the Mac could time

Shares of the readings that reached the Mac, 200 fresh sessions of 15 minutes per row. A refusal
is **safe** when the best guess from the same evidence was over 100 ms off. Otherwise a good
reading was **lost**. Two-hop made no wrong time in 265,503 and no wrong window label in 41,740.
With 1,800 independent sessions, that puts the simulated rate below about 0.2% per session.

| Scenario | Two-hop timed | Safe refusal | Lost | Held echo timed | Today's line wrong |
|---|---:|---:|---:|---:|---:|
| Steady | 100.0% | 0 | <0.1% | 100.0% | 0 |
| **Watch 100 ms ahead** | 100.0% | 0 | <0.1% | 100.0% | 43.4% |
| Watch clock jumps | 95.6% | 0.4% | 3.9% | 95.6% | 34.5% |
| Phone and Mac clocks jump | 100.0% | 0 | <0.1% | 100.0% | 31.8% |
| Every clock restarts once | **82.5%** | 1.4% | 14.8% | **86.4%** | 0 |
| One direction 0–0.5 s slower | 24.6% | 60.6% | 14.8% | 23.8% | 0 |
| Phone stalls, late radio | 100.0% | 0 | <0.1% | 100.0% | 0 |
| Lost messages, radio gaps | 99.8% | 0 | 0.2% | 99.8% | 0 |
| All of the above | 16.7% | 63.7% | 18.1% | 15.9% | 41.4% |
| Readings sent again, IDs reused | 99.6% | 0 | <0.1% | 99.6% | 0 |

- **A wrong Watch clock cancels out.** The Mac times the same readings alike whether that clock
  is right or 100 ms ahead, because no two wall clocks are ever compared.
- **Slow directions are refused, not guessed.** A midpoint that never refuses was wrong for 61% of
  readings with one slow direction. Two histories with the same bytes can differ by the sum
  of both round trips, so no decoder could do better.
- **Radio and LAN round trips must add up to less than about 190 ms.** Both designs held at 80 ms
  of radio delay each way and timed nothing at 100 ms.
- **Why held echo won a row.** Only where a phone wrongly kept an old clock ID. Two-hop refuses
  such a session as ambiguous, and held echo never reads that clock.
- **Why keep the phone's clock at all.** Today's phone answers the Watch at once. Without a phone
  clock, that answer can hide 2 s, and it timed only 80% of steady readings. Held echo has to
  wait for the Mac. The relay trial's 16 s Wi-Fi outage, which sharing survives today, would
  then outlast the Watch's 15 s limit on replies.

### Watch 100 ms ahead, and a stop that overtakes its start

Timing a reading is no use if the walk has already ended. The [relay
trial](https://github.com/qxlsz/mirrxor/blob/68f110b/watch_reference/README.md#lifecycle-stress-record)
found that the live gate refuses a start or check dated later than the phone's own clock. A
candidate rule lets the Watch say hello first, then repeat the last phone time it heard. The phone
then judges age by its own clock, with the same 15 s limit.

| Watch clock | Live rule, walks finished | Candidate |
|---|---:|---:|
| 5 s behind | 33% | 100% |
| 1 s behind | 83% | 100% |
| 0 to 20 ms ahead | 100% | 100% |
| 50 ms ahead | 54% | 100% |
| **100 ms ahead** | **21%** | 100% |
| 1 s or more ahead | 0% | 100% |

- **Every one of those refusals was lost availability.** None of the refused messages was stale,
  foreign or from a finished walk. The modelled live rule repeats the relay trial's 100%, 54% and 21%.
- **Disorder with the clock anywhere within 5 s, 200,000 walks.** The live rule refused 74,380 good
  messages and 32,479 bad ones, and admitted 536 bad ones, 92 of them for finished walks. The
  candidate refused 1,073 good and 19,649 bad ones and admitted no bad one. A start whose stop
  overtook it outside the pairing repeats another pairing's clock, whatever the Watch clock says.
- **The candidate is not free.** With both clocks right, its hello cut finished walks in those
  schedules from 29% to 24%.
- **This is no case for a wider tolerance.** The live gate keeps 0 to 15 s. A wider one would need an
  offset nobody has measured, and would still admit the finished walks.

### One measurement, one ID

`walk` and `sample.id` name a measurement. The Watch app gives the ID once, and sending the
reading again repeats it with new send stamps. In the sent-again sessions, 53,990 copies arrived for
33,845 IDs. Each was listed once. All 136 IDs that were reused for another measurement were
caught, and those get no content and no time. What was measured and how well its time is known are
separate answers, so a reading whose time is refused stays listed.

### Message format, version 1

| Message | Carried by | Content |
|---|---|---|
| Watch message | `sendMessageData` | walk ID, kind, `sent_us`, `wall_unix_us`, the last phone time heard. A sample adds `id`, `at_unix_us` and thousandths of a BPM |
| Phone reply | its reply handler | phone clock ID, `sent_us` |
| Phone line | pinned TLS | phone clock ID, `sent_us`, `wall_unix_us`, the last Mac time heard, and a Watch message with its `got_us` |
| Mac reply | pinned TLS | Mac clock ID, `sent_us` |

`at` is the reading's own time on the Watch wall clock. `sent` is the sender's elapsed clock just
before the call, and `got` the receiver's first thing in the callback. An elapsed clock starts with
its walk, pairing or receiver. A decoder accepts only the exact bytes its own encoder would write.
It refuses other versions, wall times not counted from 1970 in microseconds, and elapsed times over
a day. The longest line is 459 bytes. Today's receiver reads 256 and ends the session on any
timed line, so neither format can pass for the other.

### Can the path carry it?

Yes on paper. Apple's documentation supports each step and promises no speed.

- `sendMessageData` [delivers in order and returns a reply](https://developer.apple.com/documentation/watchconnectivity/wcsession/sendmessagedata(_:replyhandler:errorhandler:)).
  Both callbacks run [on a background thread](https://developer.apple.com/documentation/watchconnectivity/wcsessiondelegate),
  so `got` can be read before the main thread is involved.
- The Watch app stays [reachable in the background during a workout](https://developer.apple.com/documentation/watchconnectivity/wcsession/isreachable).
- `ContinuousClock` [counts through sleep, and its values mean nothing outside one run of the
  program](https://developer.apple.com/documentation/swift/continuousclock). Hence an ID per clock.
- Time since boot [may not leave the device, but time between events inside the app
  may](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons).
  `SessionClock` can only produce the second kind.
- [Workout mirroring](https://developer.apple.com/documentation/healthkit/hkworkoutsessiondelegate/workoutsession(_:didreceivedatafromremoteworkoutsession:))
  could replace the first hop, but has no reply handler and may hold data for minutes while the
  phone app is suspended.

On this Mac's real clocks, the Swift codec sent timed lines through the app's unchanged certificate,
pin and token code. With the Watch 100 ms ahead, 11 of 12 readings landed within 3 ms of the truth
against a stated 28 ms, and the lead itself was measured as 73 to 130 ms. The twelfth was refused
because its clock stepped while it waited. With a slow return all 12 were refused, where a midpoint
would have been 131 ms off. The phone side was a real `WCSessionDelegate`. The radio was modelled.

### Device assumptions still open

| Assumption | Known | A bench must show |
|---|---|---|
| Radio round trip is short | Nothing. Neither Apple's pages nor its headers give a delay, and a search found no measurement | Shortest radio plus shortest LAN round trip under 190 ms |
| The Watch app is running | Only in the foreground or a workout. **Desk mode runs no Watch app, so its readings cannot be timed this way** | Which mode a calibration session would use |
| Callbacks run promptly | On a background thread, in order | Delay with the wrist down and the phone busy |
| Watch and phone clocks agree | A Watch lead longer than the message delay ends a live walk | The lead, which `watch_leads()` bounds |
| A heart-rate date marks the beats | It is [the sample's start](https://developer.apple.com/documentation/healthkit/hksample/startdate) | How far it trails the beats. The bounds cover the date only |
| Clock changes are announced | [Posted when the clock is changed](https://developer.apple.com/documentation/foundation/nsnotification/name-swift.struct/nssystemclockdidchange) | Whether automatic corrections count. A step that reverses between two checks is otherwise invisible |
| The Watch's elapsed clock keeps time in sleep | Documented | That it does on a real Watch |

### Limits

- **Nothing ran on a Watch or an iPhone.** The live and candidate walk rules are models written from
  source. The candidate has no Swift version and is not wired into anything.
- **Every delay is invented.** The shares describe these settings, not real use. Only the 190 ms
  budget follows from the 100 ms limit itself.
- **The simulator shares some beliefs with the rule.** Clocks drift by less than 500 ppm, and nothing
  arrives before it was sent. A clock that breaks either is caught only if the error is large.
- **A clock step that reverses between two checks leaves no trace** unless the Watch app sends one more
  check when it is told of the change.

### Next decision

Updated by [what to decide next](#what-to-decide-next).

1. **Approve one signed bench session, or stop here.** Log clocks only, no heart rate, for 30 minutes
   on one Watch, iPhone and Mac. It needs a device pair and signing, which this trial did not use.
   Use this format for it even though gate 3 prefers held echo, because only the phone's clock shows
   which hop is slow.
2. **Then choose one design.** Take held echo if the phone may wait for the Mac before answering.
   Otherwise keep the phone's clock. Drop calibration over this path if the round trips exceed 190 ms.
3. **Leave the live gate alone until that log exists.** Merge the relay trial's fixes first. They are
   not on this branch.

## When a clock starts again

Follow-up to the failed part of gate 3 above. [Locked plan and amendments](PLAN.md#restart-follow-up).

**A restart does little harm. Reusing its clock ID does.** With a new ID for every run of a clock,
both designs timed 98–100% of readings unless one direction was slow. When only the phone kept its old
ID, the frozen two-hop rule refused every reading, though just one quoted time in 570 was misleading.
A recovery rule for saved lines, rule 3, won them back with no wrong time. So gate 3 no longer speaks
against the phone's clock. Everything here is simulated.

### Decision record

The first five points were committed in a91946c before any of this follow-up's code.

- **Claim and gap.** Held echo beat two-hop only in restart. On the exposed seeds the gap is entirely
  in sessions where the phone kept its old clock ID. Unknown is what such a reset really destroys on
  each hop, and whether the rest can be recovered without a wrong window.
- **Closest alternative.** For the design, held echo, the simpler phone that adds no clock. For the
  recovery, [pyxdf](https://github.com/xdf-modules/pyxdf/blob/6c7cc1a/src/pyxdf/pyxdf.py#L832), which cuts
  a stream where its clock goes backwards, or jumps by over 1 s after a gap of over 5 s. It guesses
  by threshold and never refuses. SNMP avoids the problem at the source with a [count of
  restarts](https://www.rfc-editor.org/rfc/rfc3414.html#section-2.2.2) beside the time since the last
  one. No novelty is claimed.
- **Value.** A pass removes the one reason to prefer held echo on yield. A failure keeps it.
- **Decisive test.** Two histories with the same bytes in which a quoted time comes from different runs
  of the phone's clock. Then fresh sessions scored for wrong windows and usable share.
- **Bounds.** Synthetic inputs and public sources. Offline only. No message, limit or live file changes.
- **Outcome.** All seven gates pass on fresh seeds. On the scenario that failed, the frozen rule timed
  76.9% of readings, held echo 86.8% and the recovery rule 98.4%.

### What a reset destroys

One clock starts again in each of 200 sessions and keeps its old ID.

| Clock | Hop whose evidence contradicts itself | Quoted times from the older run | Frozen rule timed | Rule 3 | New ID per run |
|---|---|---:|---:|---:|---:|
| Phone | both, every time | 294 of 168,132 | 0 | **100.0%** | 100.0% |
| Mac | LAN, every time | 287 of 168,205 | 48.9% | **99.2%** | 99.3% |
| Watch | radio, every time | 0 of 168,818 | 0 | **75.6%** | 99.9% |

- **What is lost is which run a quoted time came from.** Every other stamp in a message was made by the
  run that sent it, and shows when that clock started. The phone's clock sits on both hops, so its
  reuse breaks both. Held echo never reads it.
- **No rule can win that back.** In two histories with the same bytes, the phone's new run answers at
  once, or its old run's answers arrive 8 s late. The readings belong 2 s apart. The frozen rule times
  both and is wrong in one. Rule 3 refuses both. With a new ID, or in held echo, the bytes differ.
- **A reused walk ID costs more,** because it names readings as well as a clock. When the app counts from
  one again, two readings share an ID and neither may be used. That took 22% of readings and left
  45% of windows usable against 87%.

[Rule 3](bridge/recover.py) drops the quotes in doubt, cuts an ID wherever a restart cannot be ruled out,
and hands each piece to the frozen rule under its own name. The 100 ms limit stays.

### Wrong windows and usable share

Share of delivered readings timed / share of eligible windows labelled. Each clock starts again once or
twice, and keeps its old ID in half the sessions. 300 fresh sessions per row, 100 in the last column.
Sessions without any restart gave 100.0 / 85.6 on 100 development seeds.

| Scenario | Frozen rule | Held echo | Held echo + rule 3 | **Rule 3** | New ID per run |
|---|---:|---:|---:|---:|---:|
| Restarts only | 36.2 / 30.8 | 54.3 / 46.2 | 89.7 / 70.0 | **90.3 / 70.5** | 98.9 / 84.6 |
| One direction 0–0.5 s slower | 7.3 / 25.4 | 13.2 / 41.7 | 22.6 / 64.9 | **23.8 / 65.5** | 21.8 / 76.8 |
| Copies, reading IDs given twice | 33.1 / 24.8 | 52.3 / 38.6 | 87.8 / 56.6 | **88.3 / 57.2** | 97.8 / 71.4 |
| Watch clock jumps | 33.0 / 27.4 | 53.6 / 44.8 | 89.0 / 69.0 | **89.6 / 69.5** | 97.9 / 81.9 |
| Walks stopped and begun again | 35.2 / 29.4 | 54.9 / 46.2 | 85.8 / 64.5 | **86.4 / 65.0** | 98.7 / 82.6 |
| Late radio, crash after crash | 32.2 / 27.4 | 52.6 / 45.4 | 88.2 / 69.2 | **88.7 / 69.5** | 98.0 / 83.8 |
| All of the above | 6.1 / 22.5 | 8.9 / 36.5 | 14.7 / 50.0 | **15.4 / 50.5** | 14.5 / 67.1 |

- **Rule 3 labelled 2 of 52,400 windows wrongly and none of 494,758 times.** Both windows are one lost
  reading in one session, played with old and with new IDs. Every design makes the same mistake, and
  no clock is involved, as explained below. No label crossed a stop or a restart. With 2,700
  independent schedules, that puts wrong answers caused by a clock below about 0.11% of simulated
  sessions at 95% confidence.
- **Held echo needs the same cure.** A reused Watch or Mac ID hurts it as much as two-hop. With the cure
  the two stay within 1.3 points of each other, and held echo is never more than half a point ahead.
- **Where every ID is new, rule 3 costs at most 0.6 points of readings and no window.** In the nine other
  scenarios of the two-hop simulator it lost under 0.1 point, and gained four in combined.

### What it takes for granted

100 sessions each with one assumption broken on purpose. Not gated. No window came out wrong.

| Broken assumption | Rule 3 timed | Wrong times: rule 3 | Frozen rule | Held echo |
|---|---:|---:|---:|---:|
| Replies arrive up to 40 s late | 59.0% | 0 | 1 | 1 |
| A new walk gets readings from before it began, and the Watch clock steps | 85.5% | 2 | 2 | 2 |
| The Watch's elapsed clock stops in sleep | 14.4% | 0 | 0 | 0 |
| The radio mixes up the order | 89.6% | 0 | 0 | 0 |

- **No restart has been seen on a device,** and neither has an ID that outlived one. The prototype's
  `SessionClock` draws its ID and its start together, so a phone clock can only do so if someone
  saves the ID. A Watch app is likelier to. After a crash watchOS [asks it to recover the
  workout](https://developer.apple.com/documentation/healthkit/hkhealthstore/recoveractiveworkoutsession(completion:))
  at the next launch, but clock readings [compare only within one run of a
  program](https://developer.apple.com/documentation/swift/continuousclock). The walk goes on and its
  clock cannot.
- **Rule 3 trusts that no round trip takes 15 s.** The two histories above show what happens otherwise.
- **Two of its three parts prevented nothing in the locked sessions.** Only hand-written cases show the
  15 s wait and the date check stopping a wrong time. Each costs up to 1.4 points.
- **A reading can vanish without a trace.** If the app gives one ID to two readings and the first is
  lost, or drops a reading before numbering it, the window passes as complete under every rule.
- **A reading from before its walk is timed late if the Watch clock stepped back in between.** The live
  app drops readings dated before the walk, but it goes by the same clock.

### What to decide next

1. **Fix the message format first.** Approve one change to the timed prototype. Each run of the Watch
   clock gets an ID apart from the walk ID. Reading numbers never start again within a walk, and are
   given before the app drops anything. A new ID per run was all the frozen rule needed here, in
   either design. No live file is involved. The [format below](#one-format-for-both-halves) does this, except
   that it counts from one in every run, since each run has its own ID.
2. **Keep rule 3 for saved logs only,** as the safety net for a log in which an app was relaunched.
3. **Choose between the designs on the bench, as before.** What remains is whether the phone may wait for
   the Mac before it answers. Quit and relaunch each app once in that session.

## One format for both halves

Follow-up that joins the restart trial with the steady gate. [Locked plan, two failed scorings and the last
one](PLAN.md#trace-contract-follow-up). [The line, the file and what both apps have to
change](trace_contract/README.md).

**The clock and identity half holds. The label half does not while the pulse keeps changing.** With a new ID for every
run of a clock and three fields for every reading, no window passed as complete while it lacked a reading that the Mac
had been told of, even when the app repeated its IDs. No label came from another sensor or from desk mode, and no row was
dropped. But the steady gate gets 1.4% of its labels wrong by over 2 BPM when something new begins every one or two
minutes, and 0.07% otherwise. Better clocks do not change that. Over all sessions it is 0.26%, inside the 0.5% that was
asked for, but that mean mostly says how many calm sessions were simulated. Everything here is simulated.

### Decision record

The first five points were committed in 62e1089 before any of this follow-up's code.

- **Claim and gap.** The clock trials say when a reading was measured and nothing about its BPM. The [steady
  gate](https://github.com/qxlsz/mirrxor/blob/2d04dd0/docs/wearables.md#steady-state-watch-pairing-gate-for-comparison-traces)
  judges the BPM and was given exact clocks and every reading. Unknown is whether it stays safe when readings
  go missing or cannot be timed while the pulse changes, and which fields a line needs so that a repeated ID
  can never hide a lost reading.
- **Closest alternative.** No format change at all. The gate on today's line, trusting the Watch's wall clock.
  For the fields, [RTP](https://www.rfc-editor.org/rfc/rfc3550.html#section-5.1) has long named a source by a
  random number, which [may change when a program is restarted](https://www.rfc-editor.org/rfc/rfc3550.html#section-6),
  and counted its packets so that a loss shows. No novelty is claimed.
- **Value.** A pass gives the device bench one format to build, once. If the gate alone does as well, steady
  labels need no new format.
- **Decisive test.** Two histories whose lines differ only in random IDs although one lost a reading. Then sessions
  with a known pulse, scored for wrong labels, labels from another sensor and steady windows kept.
- **Bounds.** Synthetic inputs and public sources, offline. Nothing under `watch_reference` or in the Mac app
  changes. Every label stays provisional.
- **Outcome.** The format, its time bounds, the source check and the complete windows are proposed for one device bench.
  The gate's labels are not, except for sessions whose pulse holds still or changes every few minutes. Two earlier
  versions failed. The clock and identity half was repaired each time and scored again on fresh seeds.

### What a reading has to carry

| A line carries | The app | Complete windows | Wrong |
|---|---|---:|---:|
| One ID that is also the count, in the restart trial | gives some of them twice | 52,400 | **2** |
| `sample_id` alone | proper | 31,598 | **7,474** |
| All three fields | proper | 22,165 | 0 |
| All three fields | gives a number, an ID or both twice, eight ways | 26,539 | 0 |
| No `previous_sample_id` | gives a number twice and does not count on | 2,959 | **241** |
| No closing rule | gives both twice, and the next reading is lost | 2,861 | **42** |

- **A random ID alone makes it worse.** It names what arrived and says nothing of what did not, so 24% of the windows
  passed as complete with a reading missing. The lines look the same whether the sensor was quiet or a reading was lost.
- **The count, the link and the closing rule each stop one thing.** The count shows a plain loss. The link to the reading before
  shows a number given twice. The closing rule asks that the reading after the last one needed has arrived too, and
  shows a whole stamp given twice. It adds no field and costs complete windows, 76.3% against 83.2% where every
  clock restarts.
- **On the old schedules that had the fault, it is gone.** That includes the very session behind the two wrong windows.

### Labels

Share of labels over 2 BPM off, and in brackets how many were over 5. 200 fresh sessions of 15 minutes per row. In the
bold ones something new begins every 60–150 s. The live rule is what the app does today. Clock only is the restart trial, with
the mean of the readings in each complete window. Gate only runs the steady gate on today's line. Old fields joins both
halves as they were. The last column is the share of the labels that perfect clocks would give.

| Session | Live rule | Clock only | Gate only | Old fields | Contract | Labels kept |
|---|---:|---:|---:|---:|---:|---:|
| Calm | 35% (682) | 6% | 0 | 0.01% | 0.01% | 100.0% |
| **Changing** | 51% (6,186) | 25% (10,249) | 1.43% | 1.42% | 1.42% | 99.9% |
| Rare changes | 42% (2,643) | 15% (3,140) | 0.18% | 0.18% | 0.18% | 99.8% |
| Restarts, all at once | 35% (630) | 7% (4) | 0.03% | 0.02% | 0.02% | 99.4% |
| Restarts, Mac stays up | 35% (632) | 7% (1) | 0.09% | 0.10% | 0.10% | 98.8% |
| **Lossy** | 53% (5,245) | 25% (4,203) | 1.90% | 1.91% | 1.91% | 99.5% |
| **Storm** | 59% (7,093) | 26% (4,121) | 11.51% (607) | 1.24% | 1.15% | 91.0% |
| **Strap** | 56% (8,235) | 33% (18,781) | 8.62% (1,099) | 8.63% (1,099) | 1.53% | 99.9% |
| Late strap | 39% (3,424) | 8% (138) | 5.47% (4,779) | 4.54% (3,265) | 0.11% | 60.4% |
| Desk | 44% (601) | no label | no label | no label | no label | – |
| Slow workout | 44% (579) | 44% (8,679) | no label | no label | no label | – |
| **Replays** | 51% (5,299) | 27% (5,174) | 1.05% | 0.89% | 1.09% | 95.0% |
| **Everything** | 62% (9,113) | 30% (5,725) | 18.12% (1,120) | 2.72% (14) | 1.80% | 84.3% |

- **The error is the gate's own.** Perfect clocks give 1.4% in the bold rows. A slow fall and a sudden rise can cancel out within
  the 80 s it looks at, and a step of 5 BPM or a climb of 0.1 BPM a second can hide in the errors of the readings.
- **It depends on how often the pulse changes.** 1.4% every 60–150 s, 0.18% every 200–400 s with the usual losses, 0.01% when nothing
  changes. The gate's own trial had one change per run.
- **For steady labels alone, today's line would do,** as long as the Watch's wall clock is right and nothing but its own sensor
  is worn. In Storm, where that clock jumps, gate only was wrong for 12% of its labels, by up to 77 BPM. With a strap it gave
  26,085 labels next to another sensor's readings. The contract gave none.
- **One second is close enough for a label.** In Storm, where one direction is slow, bounds within 100 ms left 20% of the
  labels, and the gate's own limit of 1 s left 91%. The wrong share was 1.2% with the first and 1.1% with the second.
- **Late strap keeps fewer labels on purpose.** A strap reading without a time withholds every window before it arrived.
- **`workout_mode` never changed an answer.** The cadence or the missing Watch clock already stopped all 352,010 desk and slow
  windows. The assignment asked for the field, and it says why there is no label.

### Gates

| Gate | First, 115db8a | Second, ebd0115 | Last, d5693e9 |
|---|---|---|---|
| 1 IDs and time bounds | **Fail.** One repeated stamp | **Fail.** One late reading | Pass. 32 of 1,321,280 complete windows were wrong, all for a late reading that no line mentions. All 351,039 bounds held |
| 2 Labels | **Fail** while the pulse keeps changing | The same | The same. 0.26% over 2 BPM in all, none over 5 |
| 3 No label from another source | Pass | Pass | Pass |
| 4 Nothing dropped | Pass | Pass | Pass. 2,260,974 rows in 3,787 files |
| 5 Yield | Pass | Pass | Pass. 89.1% of calm windows. 99.4% of what perfect clocks give in restarts, 98.8% while the Mac stays up. There the old fields kept 87.6% |
| 6 Need | Pass | Pass | Pass, with `workout_mode` idle |
| 7 Isolation | Pass | Pass | Pass. Old results come out byte-identical and all old tests pass |

### What the earlier versions got wrong

- **One repeated stamp.** The app gave a reading the whole stamp of an older one. The older one was lost, and so was the only
  reading whose link would have shown it. The closing rule comes from this case.
- **One late reading.** It was handed over 85 s late, and the Watch clock had stepped back meanwhile. Its date fits two moments,
  and the matcher took the wrong one. A reading without a time now casts doubt on both.
- **What the simulator could not show.** An independent review of the code handed a strap reading over late, and 36 windows around
  its true place kept their labels. Two sources with one date upset the matcher, and the file checker let a date
  through. All of it is repaired and tested, and the scenario `late strap` comes from it.
- **Extra rules for labels.** Using only files in which most windows were steady did not help enough. Nor did some seventy
  other simple rules on development seeds. None was adopted.

### Limits

- **Nothing ran on a device.** Every delay, loss and fault is invented. A steady pulse is perfectly flat here. A real one
  wanders, so expect fewer labels.
- **A reading that no line mentions fools every receiver.** With every eighth one hidden by the app, 48% of the complete windows were
  wrong. In `late strap` 32 windows lacked one that came late and then got lost.
- **The source is taken on trust.** If the Watch calls a strap eligible, nothing here notices.
- **The gate keeps its own limits.** Among them are bursts. Of 10–20 BPM for 4–10 s, they left 6% of the labels wrong, by up
  to 6 BPM.
- **Restarting everything at once is the easy case.** Each file then holds one run of every clock, and even the old fields lose
  nothing.

### What to decide next

1. **Approve this format for the signed bench,** in place of version 1. The [contract](trace_contract/README.md#changes-needed-in-watchreference)
   lists every place that changes in both apps. Nothing live changes before that.
2. **Check one thing first.** If Health holds only one value every 30 s during a walk, the source of the values between cannot be
   shown, and no window can get a label.
3. **Give the gate its own trial** against a pulse that changes every minute or two. The file lists every reading, so a better
   gate can be run on sessions already recorded.

## Reproduce

Python 3.9 or later on macOS, standard library only. The first four result files are
byte-identical on 3.9 and 3.15. The last was made on 3.9, and a short run of the same
program with three seeds gives the same bytes on 3.9 and 3.13.

```sh
cd experiments/clock
python3 -m unittest -v       # 147 tests, about 40 s
python3 evaluate.py          # locked comparison, about 15 s, writes results.json
python3 stress.py            # broken assumptions, a few seconds, writes stress.json
python3 -m bridge.evaluate   # two hops, about 30 s on 12 cores, writes bridge/results.json
python3 -m bridge.evaluate_restarts   # restarts, about 3 min on 14, writes bridge/restarts.json
python3 -m trace_contract.evaluate    # lines, files and labels, about 15 min on 2, writes trace_contract/results.json
```

The two-hop tests build the Swift code with the command line tools. Three of the 147 also need
`cryptography`, set up as in the [relay instructions](../../watch_reference/README.md#synthetic-checks). One runs
the Mac app's own trace code and needs Python 3.10 and commit 5ba3b0e. All four are skipped otherwise. The
trace contract takes the gate and the pulse model from [experiments/support](../support/).

**Changes after the lock.** Before scoring, added the Mac-only baseline, the yield
ceiling and 0.9 ms of skew between paired clock reads, and fixed two matcher flaws. After
scoring at 2b383ed, fixed the test harness for the sleep guard, which had wrongly shown
that guard as idle. Stress tests then found that out-of-order backlogs were labelled
with readings missing (132 of 1,346 windows), so late readings now cast doubt on their
own windows. Bounds were indexed for speed. The simulator, truth and baselines have not
changed since that freeze, and the comparison table and gates 1–4 came out identical
after every change.
