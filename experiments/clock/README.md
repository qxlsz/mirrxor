# Matching Watch readings to Mac windows · Sprint 01, trial 7

**The current Watch line cannot be matched safely. Add clock evidence to it.** With
only `timestamp_utc` and `bpm`, two different histories can look identical to the Mac
while the readings belong to different windows. A reference matcher that reads a timed
line made no wrong labels in 1,800 simulated sessions, and stays silent when it cannot
be sure. It missed one locked gate, so use it as an offline audit until the real round
trip is measured. Everything here is synthetic. No Watch, phone or camera was involved.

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
  and the simulator hides it. A phone relay or HTTPS adds delay, which costs yield.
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

Follow-up to this trial, using the same rules and [locked plan](PLAN.md#two-hop-follow-up).
**Status: locked, not yet run.**

- **Claim and gap.** The timed line above assumed one link. [Ordinary watchOS apps cannot
  open one](https://developer.apple.com/documentation/technotes/tn3135-low-level-networking-on-watchos),
  so a reading crosses Watch Connectivity to the iPhone, then pinned TLS to the Mac. That adds
  a third clock and an unmeasured wait inside the phone. Untested is whether the Mac can still
  time a reading to the 100 ms [already set for calibration](../../docs/experiment-sequence.json),
  and whether a Watch clock 100 ms ahead or an overtaken start breaks it.
- **Closest alternative.** A phone that adds no clock and answers the Watch only after the
  Mac has answered it. For the estimate itself, NTP's [root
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

## Reproduce

Python 3.9 or later on macOS, standard library only. Both result files are
byte-identical on 3.9 and 3.15.

```sh
cd experiments/clock
python3 -m unittest -v   # 32 tests, about 10 s
python3 evaluate.py      # locked comparison, about 15 s, writes results.json
python3 stress.py        # broken assumptions, a few seconds, writes stress.json
```

**Changes after the lock.** Before scoring, added the Mac-only baseline, the yield
ceiling and 0.9 ms of skew between paired clock reads, and fixed two matcher flaws. After
scoring at 2b383ed, fixed the test harness for the sleep guard, which had wrongly shown
that guard as idle. Stress tests then found that out-of-order backlogs were labelled
with readings missing (132 of 1,346 windows), so late readings now cast doubt on their
own windows. Bounds were indexed for speed. The simulator, truth and baselines have not
changed since that freeze, and the comparison table and gates 1–4 came out identical
after every change.
