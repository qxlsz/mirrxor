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
