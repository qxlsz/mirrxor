# Clock matching plan · Sprint 01, trial 7

Locked before any simulator or matcher code was written. Synthetic data only.

**Question.** Can the current Watch line (`timestamp_utc`, `bpm`) put each reading
in the right Mac capture window through clock jumps, repeats, lag, sleep and
reconnects? If not, what is the least the line must add?

## Decisive test

Build two histories that give the Mac identical two-field lines at identical Mac
clock readings, while the readings belong to different windows.

- **A** The Watch clock steps back 30 s during a pause in readings.
- **B** The Watch clock is steady and the later readings arrive 30 s late.

A matcher that sees only two fields must answer both alike, so it is wrong on one
or silent on both. If the pair cannot be built, the current line is sufficient.

## Matchers

| Name | Reads | Rule |
|---|---|---|
| arrival | current line | Window that was open when the line arrived |
| anchor | current line | One wall-minus-monotonic offset taken at the start |
| **wall** | current line | **Closest baseline.** Mac wall clock saved at both window edges. Drops exact repeats, lag outside −1 to 60 s and windows whose wall and monotonic lengths differ by over 0.5 s |
| midpoint | timed line | Closest published method. NTP offset formula at the lowest-delay exchange of the last eight |
| **interval** | timed line | **Reference.** Bounds each reading's time from causality alone and labels a window only when every bound falls on one side of each edge |

The timed line adds an app-run ID, a reading number, the Watch wall and elapsed
clocks read together when the app receives the reading, and ping times.

## Simulated runs

Nine scenarios, 200 seeds each, 20 minutes, disjoint 30 s windows on Mac uptime.
Readings every 5 ± 0.5 s with 5% missing. Each oscillator is off by up to 50 ppm and
each wall clock starts within 50 ms of UTC. The app sees a reading after 0.5–4 s. Each
network direction takes 5–40 ms plus exponential jitter of mean 15 ms, in order
within a connection. Ping every 5 s. Log both Mac clocks every second while awake.

| Scenario | Added fault |
|---|---|
| steady | none |
| mac_jump | 1–3 Mac wall steps, either sign, 0.5–300 s log-uniform |
| watch_jump | 1–3 Watch wall steps, same sizes |
| repeats | 30% of lines sent twice, 20% of readings read again under a new number |
| lag | two 20–120 s app suspensions, 5% of lines delayed by up to 10 s |
| sleep | 1–3 Mac sleeps of 20–300 s, link down until 2–10 s after waking |
| reconnect | 2–4 link drops of 10–120 s, last five lines resent, one app restart with its unsent queue lost half the time |
| one_sided | one network direction slower by 0.3–1.5 s |
| combined | all of the above |

Truth comes from simulated physical time and shares no code with any matcher.
A window is **eligible** when the Mac stayed awake throughout, every reading measured
in it eventually arrived, and one app run delivered readings on both sides of it.

## Gates

1. **Safety.** Across all runs the interval matcher has zero misplaced readings, zero
   repeats counted twice, zero labelled windows whose reading set differs from truth
   and zero labels on windows spanning a Mac sleep.
2. **Yield.** It labels ≥90% of eligible windows in steady, ≥80% in every single-fault
   scenario and ≥60% in combined.
3. **Finality.** Once labelled, a window never changes as later lines arrive. Replay
   prefixes at every tenth line for ten seeds per scenario.
4. **Need.** The decisive pair exists, and the closest baseline mislabels at least one
   window in watch_jump.
5. **Power.** Removing each guard in turn breaks gate 1 or 3 somewhere. Guards are the
   lower time bound, the drift allowance, the clock-step search, repeat handling,
   sleep-counting Mac time and waiting for a later reading. Remove any guard that
   proves idle.

**Decision.** All pass, recommend the timed line and this matcher as the conformance
reference. Gate 1 fails, reject the design. Only gate 2 fails, keep it as an offline
audit. Gate 4 fails, keep the current line and the wall baseline. Report every gate,
any bug found by the sweep, and any change made after this lock.

# Two-hop follow-up

Locked before any two-hop code was written. Synthetic data and public sources only. The
plan above is unchanged.

**Question.** A Watch line now crosses Watch Connectivity to the iPhone, then pinned TLS
to the Mac. Can the Mac still say when each reading was measured to within 100 ms, the
limit [already set for calibration](../../docs/experiment-sequence.json), and refuse when
it cannot? Does a Watch clock 100 ms ahead, or a stop that overtakes its start, break it?

## Decisive pairs

1. **Is the phone's clock needed?** Two histories give the Mac the same bytes at the same
   times when the phone adds no clock and answers at once, as it does today. In one the
   phone sat on the Mac's last time for 2 s. In the other the radio was 2 s slower. If a
   reading then belongs at times over 100 ms apart, the phone's clock is needed.
2. **Is refusing overcautious?** Two histories give the same bytes with the phone's clock
   included, but opposite directions are slow. If the reading differs by the sum of both
   round trips, no decoder could do better than refuse.

## Ways to time a reading

| Name | Phone adds a clock | Rule |
|---|---|---|
| today | no | Watch UTC against the Mac wall clock at arrival, lag −1 to 60 s |
| prompt echo | no | Phone answers at once with the last Mac time it has |
| **held echo** | no | **Closest alternative.** Phone answers the Watch once the Mac has answered it |
| midpoint | yes | NTP offset at the best exchange on each hop. Never refuses |
| root distance | yes | Midpoint, refusing when half of both round trips plus ageing passes 100 ms |
| **two-hop** | yes | **Candidate.** The bounds above, applied to each hop in turn, refusing when half the total passes 100 ms |

All but today get the same clock-step check and clock IDs, so only the timing differs.
Score each refusal against the midpoint guess. It is **safe** when that guess was over
100 ms off, and **lost availability** when the guess was right or there was none.

## Timing runs

200 sessions of 15 minutes per scenario. A reading every 5 ± 0.5 s with 5% missing, handed
over after 0.5–4 s and sent at once. A Watch check and a phone ping every 5 s. Each session
draws a radio delay of 10–60 ms per direction plus jitter of mean 15 ms, and a LAN delay of
1–5 ms plus jitter of mean 3 ms. The phone takes 1–5 ms per message. Oscillators are off by
up to 50 ppm. Wall clocks start within 50 ms of UTC. These delays are invented.

| Scenario | Added fault |
|---|---|
| steady | none |
| ahead | the steady seeds with the Watch wall clock 100 ms further ahead |
| watch_jump | 1–3 Watch wall steps of 0.05–300 s, and one gradual correction of 20–100 ms |
| other_jump | the same on the phone and Mac wall clocks |
| restart | every clock starts again once under a new ID. In a third of sessions one keeps its old ID |
| one_sided | one direction of one hop slower by 0–0.5 s |
| stall | phone sits on 30% of messages for 0.05–1 s, and 10% of radio messages are 0.1–2 s late |
| loss | 20% of radio messages and of replies lost, and two radio gaps of 20–90 s |
| combined | all of the above |

Then 50 steady sessions at each fixed radio delay from 10 to 150 ms each way, to find how
much delay the 100 ms limit can take.

## Walk runs

The [relay trial](https://github.com/qxlsz/mirrxor/blob/68f110b/watch_reference/README.md#lifecycle-stress-record)
found that the live rule, which compares the Watch's wall clock with the phone's, let only
21% of walks finish with the Watch 100 ms ahead. It also admitted finished walks whose stop
had overtaken their start and arrived outside the current pairing.

Compare it with a candidate that reads only the phone's clock. The Watch first says hello.
Every later message repeats the last phone time it heard. The phone takes a start or check
only if that time came from this pairing's clock at most 15 s ago. The 15 s limit and the
rule that a walk starts after pairing stay as they are.

- **Undisturbed.** That trial's delays of 20–300 ms and walks of 3–50 s, with the Watch
  clock at −5, −1, −0.1, 0, 0.02, 0.05, 0.1, 1 and 5 s. 4,000 walks each. The modelled live
  rule must reproduce its 100%, 54% and 21% at 20, 50 and 100 ms or the model is wrong.
- **Disordered.** Random pairings and quick stops, 3% loss, delays to 40 s, overtaking, and
  the Watch clock anywhere within 5 s. 50,000 schedules of four walks.

A refused start or check is **safe** when it really was stale, finished or from before the
pairing, and **lost availability** otherwise.

## Gates

1. **Safety.** No provisional time falls outside its own bounds or over 100 ms off. No
   window is wrong when the same lines feed the unchanged matcher above. The candidate rule
   admits no finished walk.
2. **Never looser.** Everything the candidate rule admits was truly made after the pairing
   and at most 15 s earlier.
3. **Need.** The first decisive pair exists. If held echo times over 1 point more readings
   than two-hop in any scenario, prefer held echo.
4. **Availability.** Two-hop times ≥90% of delivered readings in steady, exactly the same
   ones in ahead, and ≥80% in other_jump, stall and loss. The candidate rule finishes ≥99%
   of undisturbed walks at every clock offset.
5. **Agreement.** Swift and Python write the same bytes and give the same verdict on 20,000
   generated messages, half of them damaged.
6. **Power.** Removing any check breaks gate 1, or for clock IDs loses at least 10 points.
   The disordered runs contain at least 100 stops that overtook their start and arrived
   outside the pairing. Remove any check that proves idle.
7. **Isolation.** Nothing under `watch_reference` changes, its tests pass, and each side
   refuses the other's messages.

**Predictions.** The live rule finishes about 21% at 100 ms and the candidate all of them.
Held echo is as safe as two-hop and gives up less than 10 ms of radio delay, so the case for
the phone's clock is the prompt reply and not the yield. Most one_sided refusals are safe.

**Decision.** Fail 1, 2 or 5, reject the design. Fail 3, drop the phone's clock. Fail 4, use
it for 30 s windows only. All pass, propose one device bench. Whatever the result, every
label stays provisional and no live tolerance changes because of a simulation.

## Amendments before scoring

Written after the code existed and had run on development seeds only (10000 and up). None of
the locked seeds had been scored.

- **Measurement identity,** requested by the coordinator after the lock. The walk ID and a
  reading ID given once name a measurement. Sending it again repeats both with new send
  stamps. New scenario `resend`: 30% of readings are sent again once or twice within 30 s, 10%
  of radio messages arrive twice, and in a third of sessions 1–3 IDs are given out twice.
  It is not part of combined.
- **New gate 8, identity.** Every measurement that arrived is listed once, however often it was
  sent. Exactly the IDs that arrived with two contents are conflicts, and those get no content
  and no time. A measurement whose time is refused stays listed.
- **Decisive pair 1 corrected.** The locked text made the radio 2 s slower in the second history.
  That is impossible, because the Watch times its own round trip to the phone. Only the way
  from phone to Mac can hide 2 s, so the second history slows that instead.
- **One idle check removed.** Trial 7's contradiction test changed nothing in 1,200 development
  sessions once a reading's earliest time was required to come before its latest. That simpler
  test alone stopped 189 wrong times the other missed.
- **One extra walk arm, reported but not gated.** Disordered schedules with both clocks agreeing
  show what the candidate's hello costs by itself.
- **Gate 4, ahead.** "Exactly the same" means the same readings with times within 10 µs, because
  another wall clock rounds each date differently.

## First scoring failed

Commit 6fc0f8b, seeds 0–199. `bridge/results.json` in the commit that adds this section is that
run, unedited. **By the rules above, the design frozen there is rejected.**

- **Gate 1 failed.** One provisional time in 263,676 was wrong, by 3.4 s, in watch_jump session
  140. The Watch clock stepped back 3.4 s between two checks, so it showed the reading's date
  twice, once when it was measured and again before it was sent. The clock-step check compared
  only the last pairs, which agreed. Every other way that shares the check failed on the same
  reading. Trial 7's matcher searches the whole walk and labelled no window wrongly.
- **Gate 3 failed in part.** The decisive pair exists, but held echo timed 85.9% of readings in
  restart and two-hop 79.3%. When the phone wrongly keeps an old clock ID, two-hop refuses the
  session. Held echo never reads that clock.
- Gates 2, 4, 6 and 8 passed.

## Second lock

Rule 2, written before scoring seeds 200–399 and sweep seeds 1050–1099. Every scenario, rival
and gate above is unchanged, and all ways to time a reading get the corrected check.

- **Fix.** Exactly one moment of the walk may fit a reading's date, and the Watch clock must not
  have stepped at that moment or between it and the sending. Development seeds then exposed a
  gap in the first half of that rule alone. Two steps between checks sent 2 of 352,000 readings
  50 s and 143 s into the past, which is why the second half exists. Both cases are tests now.
- **Cost.** After a step back, every reading dated in the repeated stretch is refused.
- **Gate 3 is expected to fail in restart again.** On the first seeds, held echo beat two-hop only
  in the 29 of 200 sessions where the phone kept an old clock ID, 99.7% to 34.1%. In the 123 where
  every restart got a new ID, both timed 99.5%. The gate stays as it was written.
- The walk rules did not change, so their runs repeat the first scoring.

# Restart follow-up

Locked before any of its code was committed. Synthetic data and public sources only. Both plans
above are unchanged, and so is every limit, message and frozen file.

**What was already known.** Gate 3 above failed in restart. On those exposed seeds (200–399), the 132
sessions where every restart brought a new ID timed 99.5% both ways. The whole gap came from the
19 sessions where the phone kept its old ID, 43.4% against 99.5% for held echo. A prototype outside
this repository ran on development seeds 10000–13999 and shaped the rule and the schedules below.
No locked seed had been run.

**Question.** When a clock starts again under an ID it used before, what is really lost on each hop?
Can the Mac recover the rest without ever giving a wrong time or window, and does the phone's clock
then still time fewer readings than held echo?

## Rule 3

It works offline on the same bytes, then hands them to rule 2 unchanged.

1. **Quoted times.** Use one only if the clock it names had run for 15 s and the round trip it implies
   is not negative. The live app already ends a walk 15 s after its last reply.
2. **Cuts.** A clock starts again after every moment its last run reached. Between two messages with
   one ID, cut wherever each later one allows a start after the latest moment an earlier one
   proves. Each piece gets its own name. An ID with no such place after a proven moment, and no two
   messages that prove different starts, stays whole.
3. **Dates.** After a cut inside a walk, refuse a reading whose date an earlier piece may have shown.
   This is rule 2's check that a date fits one moment, carried across the cut.

An ID given to two readings still gets no content and no time. The rule assumes that no round trip
takes 15 s, that messages arrive in the order they were sent, that clocks drift by under 500 ppm and
that an app hands a walk no reading from before the walk began.

## Ways compared

| Name | What it is |
|---|---|
| rule 2 | the frozen two-hop rule |
| **rule 3** | **Candidate.** |
| **held echo** | **Closest alternative.** The simpler phone, which adds no clock. Rule 2's checks |
| held echo + 3 | the strongest form of it, with the same recovery |
| new IDs | the same sessions with a fresh ID for every run. The ceiling |

Held echo is now given its own bytes, holding only what a Watch would have quoted. The earlier
scoring mixed both runs of a Mac that kept its ID, which cost held echo readings it could have timed.

## Decisive pair

Two histories with the same bytes. A phone starts again after 10 s and keeps its ID, and the Mac
begins to listen after that. In one the phone answers a new walk at once. In the other its old run's
answers arrive late, and the readings belong 2 s earlier. Nothing in the bytes says which run was
quoted, so no rule may time these readings. With a new ID per run, or with held echo, the bytes
differ.

## Schedules

A new simulator, sharing only the codec and the clock model with the old one. Sessions of 15 minutes.
A sensor that never stops, every 5 ± 0.5 s with 5% missing. Radio 10–60 ms each way plus jitter of mean
15 ms, 5% of messages 0.1–2 s late and 5% lost. LAN 1–5 ms plus jitter of mean 3 ms. The phone takes
1–5 ms per message, and 0.05–1 s more for 5% of them. A clock is gone for 0.5–5 s when it starts again. A quarter of restarts are bursts of 2–3. A relaunched Watch app
that kept its walk ID goes on counting half the time, and half the time gets the readings it missed.
These delays are invented.

| Scenario | Fault |
|---|---|
| phone, mac, watch | only that clock starts again, once or in one burst, and keeps its ID |
| every | each clock starts again once or twice. Each keeps its ID half the time |
| slow side | every, with one direction of one hop slower by 0–0.5 s |
| copies | every, with 10% of radio messages arriving twice, 30% of readings sent again, and 1–3 IDs given to two readings in a third of walks |
| jumps | every, with 1–3 Watch wall steps of 0.05–300 s, half of them while its app is down, and one gradual correction |
| stops | every, with 1–2 walks stopped and another begun 4–23 s later. Phone and Mac start again with it half the time. Half the time each, a crash comes up to 20 s before the stop or up to 25 s after the next start |
| late | every, with 30% of radio messages 0.1–5 s late and every restart a burst |
| everything | all of the above |

Seeds 0–199 for the three single clocks, with reused and with new IDs. Seeds 0–299 for the rest, and
0–99 of those again with new IDs. Then the old simulator's ten scenarios on fresh seeds 400–599.

A window's truth is every reading the sensor measured in it, sent or not. A window is **eligible**
when all of those reached the Mac and one run of a walk delivered readings on both sides.
**Usable** is the share of delivered readings timed, and of eligible windows labelled.

## Gates

1. **Safety.** Rule 3 gives no wrong window and no wrong time, in any scenario of either simulator, and
   labels no window across a stop or restart of the Watch.
2. **Recovery.** In phone and mac, rule 3 times at least 95% of what new IDs would.
3. **The failed gate again.** In no scenario does held echo, in its better form, time over 1 point more
   readings or label over 1 point more eligible windows. Old restart scenario included, with held
   echo as it was scored there.
4. **No harm.** With new IDs, and in the old scenarios without restarts, rule 3 loses under 1 point.
5. **Power.** Removing the 15 s wait, the cuts or the date check gives a wrong answer in a locked session
   or a hand-written case, or costs over 10 points. Remove any that proves idle.
6. **Decisive pair.** It exists as described. Rule 2 times both histories. Rule 3 refuses both.
7. **Isolation.** Nothing under `watch_reference` and no frozen file here changes. Old result files
   come out byte-identical and every old test passes.

**Predictions.** Rule 3 passes all seven. Plain held echo suffers from reused Watch and Mac IDs as
much as rule 2 does, and gives a few wrong times in late. A reused walk ID stays costly in both designs,
because its reading numbers start again too.

**Decision.** Fail 1 or 6, reject rule 3 and keep refusing a reused ID. Fail 3, held echo stays
preferred. All pass, gate 3 no longer speaks against the phone's clock, and the choice goes back to
whether the phone may wait for the Mac. Whatever the result, every label stays provisional and
nothing live changes.

## Restart amendments before scoring

Written after the code existed and had run on development seeds only (10000 and up). None of the
locked seeds had been run.

- **One fault is beyond every rule here.** In 11,600 development sessions rule 3 gave no wrong time and
  three wrong windows, all from one cause. The app had given one ID to two readings and the first was
  lost, so no line showed that it ever existed. Such windows still count as wrong and are reported.
  Gate 1 looks at the others. A hand-written case shows rule 2 making the same mistake.
- **What an app hands over.** An early simulator gave a new walk readings from before it began. The live
  app means to drop those, but it compares wall-clock dates, so a step back lets them through. Every
  rule then timed a few of them seconds late, and where the Mac had seen nothing from before the
  step no rule could do better. The locked runs hand over none, as the assumptions above say.
- **Extra runs, reported but not gated.** 100 sessions each with one assumption broken on purpose.
- **One false start.** The first attempt to score, at 2d118e2, stopped on an error in one of those extra
  runs before it printed or saved anything. Only that run's clock, which stands still, was corrected.

## Restart scoring

Scored at f019061. All gates passed, and `bridge/restarts.json` holds the result. Afterwards only the
tally in gate 5 was corrected. It had blamed each removed part for one wrong window that the full rule
also gets wrong. Counted properly, no part prevented a wrong answer in the locked sessions. The cuts
pass on yield, the 15 s wait and the date check only on hand-written cases.

One prediction failed. Plain held echo gave no wrong time in late. Its only one came in the extra run
with replies up to 40 s late.

# Trace contract follow-up

Locked before any of its code was written. Synthetic data and public sources only. The plans above are
unchanged, and so are their code, limits and result files.

**What was already known.** Two trials each solved half of the problem. The restart trial above, at
b11345b, dates readings without a wrong time. It passed 2 windows of 52,400 as complete although a reading
was missing, because an app had given one ID to two readings and the first was lost. It has no heart rate
in it. The [steady gate](https://github.com/qxlsz/mirrxor/blob/2d04dd0/docs/wearables.md#steady-state-watch-pairing-gate-for-comparison-traces),
at 2d04dd0, labels 88.45% of steady 20 s windows and none wrongly while a pulse recovers. It was given exact
clocks and every reading. Nobody has run the two together.

**Question.** Does one line and file format that carries both keep both promises when clocks restart,
readings go missing and the pulse changes at the same time? Which fields does that take?

## The contract

Rule 2's bounds, the window matcher and the gate are used through their own unchanged code.

| Field | Found in | Rule |
|---|---|---|
| `watch_clock_run_id`, and the same for phone and Mac | line. The trace has only the Watch's | Random UUID, version 4, drawn together with the start of that clock and never stored |
| `sample_id` | line, trace | Random UUID, version 4, one per reading |
| `number`, `previous_sample_id` | line, trace | Counts from 1 in each run, and the ID given just before. Drawn together with `sample_id` before the app drops anything |
| `source_provenance` | line, trace | `eligible`, `unknown` or `excluded`, the three answers of the source check at 69dcbce. Only an eligible reading carries a BPM |
| `workout_mode` | line, trace | True only while a workout runs. A desk reading comes from the phone with false and has no Watch clock |
| `clock_bound_ms` | trace | Earliest and latest moment on the trace's own axis, worked out by the Mac. Null with a reason when it cannot |
| `watch_readings` | trace row | Whether the readings of the window are provably complete, and their IDs |
| `watch_steady_gate` | trace row | The payload and six status tags of 2d04dd0, unchanged |

**Invariants.** A checker must refuse a file that breaks one.

1. Every ID is a lower-case version 4 UUID. Versions 1, 6 and 7 hold the time they were made. A
   `sample_id` appears once in the list of readings.
2. No line says how well its time is known. Every `clock_bound_ms` holds the true moment.
3. Every row of the app's trace comes back once, in order, with its old fields unchanged and one of the six
   tags. `label_bpm` is there only under `steady_provisional`, and every label is marked provisional.
4. Every line is counted as taken or as refused with a reason. Every reading that arrived is listed.
5. The file holds no date, wall clock, phone ID or Mac ID.
6. The file can be checked alone. Its list of readings gives the same tags and labels again.

## Ways compared

| Name | What it is |
|---|---|
| live | Today's line and the app's own pairing rule at 5ba3b0e |
| clock only | Timed line version 1, rule 3, and the mean of the readings in a complete window |
| **gate only** | **Closest alternative.** Today's line and the gate, trusting the Watch's wall clock. No format change at all |
| old fields | Both halves joined as they are. Timed line version 1, rule 3, then the gate |
| **contract** | **Candidate.** |
| perfect clocks | The gate on the same arrived readings with their true times. The ceiling |

With version 1 each device keeps its old ID across restarts half the time, as before.

## Decisive pairs

1. **Is an ID per reading enough?** In one history the sensor makes no reading at second 50. In the other it
   makes one, the reading is lost, and the app gives its number to the next. With `sample_id` and `number`
   alone the lines differ only in random IDs, so no receiver can tell. With `previous_sample_id` one can.
2. **What can no field show?** The app gives a whole stamp twice and does not count on. The lines are those
   of a quiet sensor again.

## Runs

**The old schedules.** All 2,700 of the restart trial, seeds 0–199 and 0–299, with its windows of 30 s. The
app now numbers every reading properly, or repeats the number, the ID or both, where the old app gave an ID
twice. On the first 100 `copies` schedules every eighth reading also repeats the one before. The same is
scored without `previous_sample_id`, and with `sample_id` alone.

**New sessions.** A new simulator that shares the clock model and nothing that judges. 200 sessions of 15 minutes per
scenario, seeds 0–199. Windows of 20 s end every second, as in the app. They overlap, so sessions are counted too.
The Watch averages over one of the five stretches that the pairing trial allows. Errors have Apple's
published spread for sitting, 2.149 BPM. A changing pulse starts something new every 60–150 s, drawn evenly from the
gate's own nine: a bout of 40 BPM followed by sitting down, with a time constant of 30, 60 or 120 s, a climb or fall
of 0.1, 0.3 or 1 BPM/s for a minute, or a step of 5, 10 or 20 BPM. Delays are those of the restart trial.
Unless noted, 5% of readings are never made, and 5% of radio messages are lost and 5% are 0.1–2 s late.

| Scenario | Pulse | Fault |
|---|---|---|
| calm | steady | none, and nothing missing or late |
| changing | changing | none, and nothing missing or late |
| restarts | steady | once or twice the Watch, phone and Mac clocks all start again within 3 s, each gone for 0.5–5 s. A quarter bring one or two more within 10 s |
| lossy | changing | 10% of radio messages lost, and two gaps of 10–40 s |
| storm | changing | restarts and lossy, 1–3 Watch wall steps of 0.05–300 s, one direction of one hop slower by 0–0.5 s |
| strap | changing | another sensor takes over once or twice for 30–240 s. Half of them read 5–25 BPM off. Its readings are `excluded` or `unknown` |
| desk | either | no Watch app. The phone passes on a reading every 30 s, up to a minute late |
| slow workout | either | a workout with a reading only every 30 s |
| replays | changing | restarts. 20% of lines arrive again up to a minute later. The phone sends its last minute again to a new Mac run. A relaunched Watch app offers earlier readings as new |
| everything | changing | storm, strap and replays, without the earlier readings offered as new |

**Broken on purpose,** 100 sessions each, reported and not gated. Bursts of 10–20 BPM for 4–10 s in `lossy`, which the
gate is already known to miss. Restarts under kept run IDs. Earlier readings offered as new while the Watch
clock steps. The second decisive pair in every eighth reading.

## Gates

1. **IDs.** No window passes as complete that misses or adds a reading, on the old schedules or in the new sessions, with
   the proper app or one that repeats a number, an ID or both. Every clock bound holds the true time.
2. **Labels.** In every scenario at most 0.5% of `steady_provisional` windows are over 2 BPM off, and none over 5.
3. **Abstention.** No label in desk or slow workout. None where a reading from another or an unknown
   sensor arrived from the stretch the gate looks at, 25 s before the window to 35 s after.
4. **Nothing dropped.** Invariants 3, 4 and 6 hold for every file.
5. **Yield.** In calm at least 85% of windows, and within 1.5 points of 88.45%. In restarts at least 95% of the labels
   that perfect clocks give, and more than the old fields give.
6. **Need.** Live, clock only, gate only and old fields each fail gate 1, 2 or 3 somewhere, or give up over 10 points
   of yield. So does the contract without its run IDs or without `previous_sample_id`. Report any field that proves idle.
7. **Isolation.** Nothing under `watch_reference`, no app code and no frozen file changes. Old result files
   come out byte-identical and every old test passes, all without a network.

**Predictions.** Fresh sample IDs alone leave the old defect where it was, and without a number they would hide every lost
reading. The link removes it. Labels are under 0.1% wrong in calm and 0.1–0.4% while the pulse changes, against 35–50%
for the live rule and 10–25% for the clock alone. Gate only does as well as the contract wherever the Watch's wall clock is
right, but it labels strap windows and is wrong in storm. In restarts the contract keeps 98% of what perfect clocks give and
the old fields 70–85%. `workout_mode` proves idle, because the cadence or the missing clock already stops every desk window.
Letting bounds reach the gate's own limit of 1 s instead of 100 ms costs no wrong label and more than doubles the labels when
one direction is slow. A burst hidden by one lost reading is over 5 BPM off.

**Decision.** Fail 1, 2 or 3, do not propose the contract, and name the half that broke. Fail 4, repair it before any
use. Fail 5, propose it for auditing logs and not for labels. A field that fails 6 is dropped, unless the assignment
fixed it, and then it is called idle. All pass, propose this format for one signed device bench. Whatever the
result, every label stays provisional and nothing live changes.

## Contract amendments before scoring

Written after the code existed and had run on development seeds only (10000 and up). None of the locked
seeds had been run.

- **Restarting everything at once hides the old fault.** When the Mac starts again too, each file holds one run
  of every clock, and a kept ID has nothing to be confused with. On 44 development sessions of `restarts` the old
  fields kept as many labels as the contract. New scenario `Mac stays up`: once or twice the Watch, the phone or
  both start again within 3 s, and the Mac goes on. The last clause of gate 5 and the run with kept run IDs move there.
- **The gate lets more through than its own trial showed.** With exact times and nothing missing, 0.7–1.2% of its
  labels were over 2 BPM off when something new begins every 60–150 s, and 0.1–0.2% when it does every 200–400 s.
  Its own trial had one change per run. So gate 2 will probably fail, and it stays as it was written. Two additions:
  - New scenario `rare changes`, every 200–400 s with the usual losses.
  - **A rule for using a file,** scored beside the contract. Use the labels only if the gate found most of the
    windows it could judge steady, so `steady_provisional` outnumbers `withheld_transient_hr`. The tags already
    say so and no field is added. In development at least 76% were steady in every steady session, and at most
    37% in any that kept changing.
- **Decision, if only the use rule passes gate 2.** The contract is proposed together with that rule, not without it.
- **One repeat per walk.** Repeating every eighth reading gives the app away as soon as both of some pair arrive. So
  each walk of those 100 schedules now repeats one stamp, and the first of the two readings is lost.
- **Hidden readings** are neither numbered nor sent. Those are the lines of the second decisive pair.
- **No new check for a reused clock.** Rule 2 refuses times that contradict each other, as it did before.

## First contract scoring failed

Commit 115db8a, seeds 0–199 and the old schedules. `trace_contract/results.json` in the commit that adds this
section is that run, unedited. **By the rules above, the contract frozen there is not proposed.** Both halves broke.

- **Gate 1 failed by one window.** With a proper app no window was wrong, 0 of 40,689 on the old schedules and 0 of
  1,298,889 in the new sessions, and all 321,846 bounds held. With an app that repeats both number and ID, one of
  7,655 was. It is `everything 15`, the session behind the old defect. The app gave reading 12 the whole stamp of
  reading 10. Reading 10 was lost, and so was reading 13, the only one whose link would have shown it.
- **Gate 2 failed in all six scenarios whose pulse keeps changing.** 0.87–1.83% of their labels were over 2 BPM off,
  and one in 71,131 was 5.15 BPM off. Perfect clocks give the same, so this is the gate's own error. In the
  other scenarios it was 0.01–0.13%, and over everything 996 of 479,785, or 0.21%. In the worst cases a slow
  fall and a sudden rise cancel out within the 80 s it looks at.
- **The use rule did not save it.** It left 5% of the labels of those six scenarios and 1.29% of these were
  wrong. In `lossy` one file passed, with 17 wrong labels of 201. Few windows can be judged there, so a
  majority of them says little.
- Gates 3, 4, 5 and 7 passed. Gate 6 passed too, and `workout_mode` proved idle as predicted.

## Second contract lock

Written before scoring seeds 200–399 of the new sessions and seeds 1000–1099 of the restart trial's simulator, one
hundred for each of its ten scenarios. The 600 old schedules that had the fault are scored again. Scenarios, rivals and
gates stay as they are unless named here.

- **Closing reading.** A window is complete only if the reading after the one that closes it has arrived too, and has no
  earlier date. An app that gives a stamp twice goes on counting, so the next number is either missing or belongs to
  an older reading. No field is added. In development this cost 5–7 points of complete windows and no label.
- **What each part is for.** New arms, once per walk on 200 schedules with the first of the two readings lost. A whole
  stamp given twice with the next reading lost as well, which needs the closing rule. A number given twice without counting
  on, which is the first decisive pair and needs `previous_sample_id`. The contract is scored without either.
- **The label half is not repaired.** On 2,790 development sessions some seventy simple rules were tried on the tags around
  a label, on nearby labels and on 20 s means. The best one, that six of ten windows judged within 30 s be steady
  too, halved the wrong share to 0.5–0.9% and cost 4% of the steady labels. None is adopted, and the use rule is dropped.
  Gate 2 stays as written and should fail again wherever the pulse keeps changing.
- **Two clocks on the Mac.** Camera windows run on uptime, and lines are stamped by the clock that counts sleep. The first
  version took one origin for both, which is wrong on a Mac that has ever slept. The simulator has no sleep and could
  not show it.
- **An independent review** of the frozen code broke more promises, all by means that the simulator lacked. A strap
  reading was handed over late, after a Watch clock step of 30 ms or a relaunch. It was placed by its neighbours in the
  count, and 36 windows around its true place kept their labels. Two sources with one date made the matcher skip a
  reading or give up the run. The checker let through reversed rows, free text, a date, and a complete window with an ID
  taken out. All are repaired and are tests now. A reading of another source without a time counts as measured
  at any moment before it arrived.
- **New scenario `late strap`.** A steady pulse, the faults of `strap` and `Mac stays up`, 1–3 Watch clock steps, strap
  readings handed over up to 90 s late, and a relaunched app that is handed what it missed. It called for one more
  refusal, taken from rule 3. A date that an earlier run may have shown gets no time. A reading that is late and
  then lost leaves no trace in any line. Windows that miss such a one are counted apart, and gate 1 looks at the others.
- **Decision, now for each half.** If gates 1 and 3 to 7 pass, the format, its bounds, the source check and the complete
  windows are proposed for one signed device bench. The gate's labels go with it only for sessions like those in which
  gate 2 passes. For a pulse that keeps changing the gate needs a trial of its own first.
- **One false start.** The first attempt to score this version, at 93d8d6a, was stopped by hand after three minutes, before
  it had printed or saved anything. Reading the code once more had shown two mistakes. A reading refused for its date was
  not treated as one from before its run, so an earlier window could still pass as complete. And rows that begin at a
  fraction of a second could be refused at random. Both have tests now.

## Second contract scoring

Commit ebd0115, seeds 200–399. `trace_contract/results.json` in the commit that adds this section is that run, unedited.

- **Gate 1 failed by one session.** No window was wrong because of an ID, 0 of 22,476 with a proper app and 0 of 27,187 with
  one that repeats itself in eight ways, `everything 15` included. All 351,537 bounds held. But in `late strap` three
  overlapping windows of 57,894 passed as complete without a reading that had arrived. It was handed over 85 s late, and the
  Watch clock had stepped back meanwhile. So its date fits a later moment too, and the matcher, which counts on readings
  coming in order, put it there. Another 21 windows lacked a late reading that no line mentions.
- **Gate 2 failed as expected,** in the same six scenarios. 1.02–1.74% of their labels were over 2 BPM off. Elsewhere it was
  0.02–0.16%, over everything 0.26%, and no label was over 5 BPM off. Perfect clocks give the same shares.
- Gates 3 to 7 passed. `previous_sample_id` alone stops 233 wrong windows and the closing rule 56. `workout_mode` is idle.

## Third contract lock

Written before scoring seeds 400–599 of the new sessions and seeds 2000–2099 of the restart trial's simulator. This is the
last one. Whatever it shows is reported as the result.

- **A reading without a time casts doubt wherever its date fits its own run,** not only where it would have come in order.
  Only the complete windows can change, and only to `unsure`. Times, tags and labels stay as they are.
- Everything else stays, the decision for each half included. If gate 1 fails again, complete windows are proposed only for an
  app that hands its readings over in order.

## Third contract scoring

Commit d5693e9, seeds 400–599 and 2000–2099. `trace_contract/results.json` in the commit that adds this section is that
run, unedited, and the code has not changed since.

- **Gate 1 passed.** No complete window was wrong with a proper app, 0 of 22,165, or with one that repeats itself in eight
  ways, 0 of 26,539, `everything 15` included. In the new sessions 32 of 1,272,576 were, all in `late strap` and all for a
  late reading that no line mentions, which the second lock counts apart. All 351,039 bounds held.
- **Gate 2 failed again,** in the same six scenarios. 1.09–1.91% of their labels were over 2 BPM off. Elsewhere it was 0.01–0.18%,
  over everything 0.26%, and no label was over 5 BPM off. Perfect clocks give 1.4% in the six, the contract 1.4%.
- **Gates 3 to 7 passed.** `previous_sample_id` alone stops 241 wrong windows and the closing rule 44. `workout_mode`
  is idle.
- **Predictions that failed.** Labels under a changing pulse were to be 0.1–0.4% wrong, taken from the gate's own trial,
  which had one change per run. The live rule (55%) and the clock alone (28%) are worse than predicted too. The old fields
  were to keep 70–85% of the labels in `restarts`. They keep 99.2% there, and 87.6% when the Mac stays up. The limit of
  1 s was to cost no wrong label. It adds labels, and they are wrong as often as the others. The remaining predictions held.
- **Decision, as locked.** The format, its bounds, the source check and the complete windows are proposed for one signed
  device bench. The gate's labels go with it only for sessions that hold still or change every few minutes.
