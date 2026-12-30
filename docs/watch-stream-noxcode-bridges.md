# Watch readings without Xcode

This is the plan, committed before any search. Results come in a later commit and will not change this section.

## Plan, locked before browsing

Written from memory and from this repository only. No web page was opened for this sprint before this commit.
Read beforehand: the dashboard at `b7c3094`, its delayed comparison at `8003662`, the source rules at `12d471e`,
the trace contract at `ebd0115` and the native companion at `7948771`.

### Decision record

- **Claim and gap.** Someone with a Mac, an iPhone and an Apple Watch can send heart rate, SpO₂ and breathing rate to
  MirrXor after one setup, without Xcode, a developer account or an app of ours. Today the dashboard takes readings only
  by paste or file, and the companion has to be built in Xcode. Nobody here has checked what a Shortcut or a store app
  really sends, or what iOS lets it read while the phone is locked.
- **Closest rivals.** The native companion. The paste Shortcut at `8003662`. Health's own XML export, which should have
  every field but no automation.
- **Value.** A pass gives testers a path today. A fail shows that only a signed companion will do, and why.
- **Decisive evidence.** The documented fields of each route, and Apple's rule for Health data on a locked phone.
- **Bounds.** Documents only. No phone, purchase, account, participant data or production code. Every result will be
  "documented", never "tested".

### Questions

1. **Shortcuts.** Which fields does `Find Health Samples` give, and to what precision? Which automations run without asking,
   and what happens to a Health read while the phone is locked? What is the shortest one-tap path to a URL?
2. **Store apps.** Price, exact JSON, shortest interval, behaviour while locked, and who sees the data.
3. **Oura and Android.** Oura's own API against Apple Health and Health Connect. Can a Play Store app or a web page
   forward Health Connect, or does Android need a small signed app?
4. **Choice.** Which route for live comparison, and which for comparison after a session?

### Routes

| | Route |
|---|---|
| R1 | Shortcut started by one tap, posting to a URL |
| R2 | The same Shortcut started by an automation |
| R3 | The same Shortcut run on the Watch |
| R4 | Health Auto Export, free and paid |
| R5 | HealthFit, QS Access, Simple Health Export CSV and similar apps |
| R6 | Store apps that pass on live Watch heart rate over Bluetooth or the local network |
| R7 | Oura API v2 |
| R8 | Android: store bridges for Health Connect, or a web page |
| R9 | Health's own XML export, as the reference for fields |

### Gates

A gate passes only on evidence. Without it the entry reads "unverified" and counts as a fail in the ranking.

| Gate | Passes only if |
|---|---|
| G1 No build | No step needs Xcode, a developer account, a certificate or sideloading |
| G2 Fields | Every reading arrives with start, end, value and a source that tells Watch from Oura, with times good to 1 s. **Full** if a model or bundle identifier comes too. **Short** if end or source is missing or readings are merged |
| G3 Locked | New readings can still be read an hour after the iPhone was locked |
| G4 Hands-free | After setup, a session needs no action on the phone |
| G5 Direct | It posts to an address the user sets, with a secret, and no vendor server sees the readings |
| G6 In time | **Live**: within 10 s of the reading, when the dashboard drops it. **Soon**: within 5 min, the limit of the steady gate. **Later**: within 30 min of Stop, when the dashboard forgets the camera windows |
| G7 Free | $0, with any subscription the route needs |
| G8 Quick | At most 120 s to set up |

Setup time is an estimate from the documented steps, on a scale fixed now: 5 s per tap or switch, 15 s per value typed or
pasted, 30 s per app install, 60 s per account, purchase or sign-in.

### Evidence rule

- **A** is a live official page, read itself. **B** is a vendor's schema, source code or published payload. **C** is a dated
  first-hand report from a user or developer, in English or Chinese.
- Field names need A or B. Prices need the live store page. The lock rule needs A and at least one C.
- Search summaries and memory are leads, not evidence. If sources conflict, both are reported and the worse one counts.
- Stop when each gate has evidence, or after two separate attempts to find it have failed.

### Predictions

| # | Expected | Confidence | Refuted if |
|---|---|---:|---|
| P1 | `Find Health Samples` gives start, end, value, unit and the name of the source. No device, model or bundle identifier | 85% | A documented detail shows one |
| P2 | ISO 8601 dates from Shortcuts stop at whole seconds. Fractions need a custom format | 75% | Default output carries fractions, or no format can |
| P3 | Neither Shortcuts nor any app can read Health on a locked iPhone. Access ends some minutes after locking, not at once | 90%, delay 70% | Apple documents a way to read it |
| P4 | Any automation can be set to run without asking. The lock is the limit, not the trigger. Only opening an app implies an unlocked phone | 75% | A trigger that matters here always asks |
| P5 | No route through the iPhone's Health store is live. Watch readings arrive there in batches, with no delay documented by Apple | 80% | A documented bound of 10 s or less |
| P6 | Health Auto Export charges for REST automation, posts straight to the user's URL, and by default merges heart rate into minimum, average and maximum without an end | 80% | Its schema shows single readings with an end by default, or REST is free |
| P7 | Only R6 is live, and it loses the time of the reading | 65% | Another route passes G6 live, or R6 carries the time |
| P8 | A Shortcut on the Watch can read Health while the phone is locked | 35% | The action is missing on the Watch, or needs the phone |
| P9 | Oura's API gives a time without an end, every 5 min in daytime, and only after the ring has synced | 85% | An end time, or delivery before a sync, is documented |
| P10 | No web page can read Health Connect. At least one Play Store app can forward it to a user's own server | 70% | A browser interface exists, or no such app is in the store |
| P11 | The Mac can start the phone's Shortcut without a touch, by switching a Focus that both devices share | 50% | A shared Focus does not start automations |

A prediction without evidence either way stays open and is reported as open.

### Decision rule

1. **Live.** Recommend the route that passes G1, G5 and G6 live. If none does, live comparison needs the signed companion.
2. **After a session.** Among routes that pass G1, G2, G5, G7 and at least G6 later, take the one with the fewest seconds
   per session, then the shorter setup. Name a paid route only if it saves an action.
3. **Wording.** If P3 holds, MirrXor must not promise sending from a locked phone. It may promise "the next time you
   unlock it".
4. **Oura and Android** get their own answer. If no store route passes G1, G2 and G5 on Android, recommend a small signed app.
5. **No-go.** If no route meets rule 1 or rule 2, the companion stays the only path.
