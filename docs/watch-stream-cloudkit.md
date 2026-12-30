# Watch readings on the Mac through iCloud

STATUS: plan locked, no answer yet. No web page was opened or searched before this commit.

## Locked plan

Written December 29, 2026. Read beforehand: only this repository's own branches, namely the Mac app
(986246e), the Watch companion (7948771), the web dashboard (8003662), the clock work (ebd0115) and the
wearables brief (12d471e). The predictions come from memory. Memory is not evidence, so each one has to be
checked against a page read during this sprint.

### Decision record

- **Claim and gap.** One adult's Apple Watch, iPhone and Mac share an Apple Account. iCloud could carry
  heart rate and blood oxygen readings from Watch to Mac after one setup, with no QR code. Nothing in this
  repository has examined that. Today the phone app must stay open, a private link is pasted for every
  session, and sharing ends after 15 minutes.
- **Closest rivals.** (a) HealthKit on the Mac itself. If a Mac app can read synced Health data, no CloudKit
  design is needed. (b) The present local network relay, with automatic discovery added. (c) An iPhone
  Shortcut, which needs no Xcode. (d) iCloud carrying only a pairing secret while readings stay on the
  local network.
- **Value.** A pass removes the pairing step that every session repeats now. A failure on signing or rules
  saves a paid membership and a build. An open answer on speed names the one measurement worth making.
- **Decisive evidence.** Apple's capability tables and written rules, then published end-to-end timings.
- **Bounds.** Reading and arithmetic only. No device, account, build, paid service, participant data or
  change to production code. Nothing here can be a measurement of MirrXor itself.

### Questions

1. Which signing works: a free Personal Team, a paid membership, or the stores?
2. How late do readings arrive at one every 5, 30 and 60 seconds, and which limits apply?
3. Should the Watch write to CloudKit itself, or go through the iPhone?
4. What is encrypted, who can read it, and what happens to `[startDate, endDate]` when clocks differ?
5. Go, Conditional Go or No-Go? How many steps, and how does it compare with rivals (b) and (c)?

### Gates

Each gate is **pass**, **fail** or **open**. Open means no source read here settles it, and never counts as a pass.
Signing, rules and setup are judged separately for a free local build, the owner's own devices under a paid
membership, and other people through TestFlight, the App Store or a Developer ID download.

| Gate | Passes only if | Fails if |
|---|---|---|
| 1 Signing | Apple's capability tables grant that team iCloud and push on watchOS, iOS and macOS | A table withholds either one on any of the three |
| 2 Rules | No written Apple rule for that way of distributing bars health readings from iCloud | A rule bars it, whether or not it is enforced |
| 3 Live | A published measurement puts 95% of readings on the Mac within 15 s, at one every 5 s. The Mac app already calls anything older stale | A measurement shows worse, or Apple documents holding back delivery at that rate and offers no way to ask for the data instead |
| 4 Nothing lost | Apple documents catching up on every missed change, so a late or dropped push costs time and never a reading | A dropped push can lose a reading for good |
| 5 Watch alone | Private database saves are documented for watchOS and allowed while a workout keeps the app running | Either is missing |
| 6 Private and complete | Value, both dates, `sourceRevision` and `device` all fit in encrypted fields that the developer cannot read, with no MirrXor server | Any of them has to be stored in clear, or the developer can read it |
| 7 Clock | A documented server time on each record can bound the Watch-to-Mac offset to 1.0 s, the limit of the existing steady gate | No such time exists, or it cannot be tied to both clocks |
| 8 One setup | No QR code, link or code at any time, at most 8 actions once, and no pairing action per session | Any of these is exceeded |
| 9 Oxygen stream | A third-party app can request repeated blood oxygen readings during a session | It can only pass on readings that the system happens to take |

The 100 ms needed for calibration is reported next to gate 7 and is not expected to be met.

### Hypotheses and predictions

| # | Prediction | Refuted by |
|---|---|---|
| H1 | A free team gets neither iCloud nor push on any platform. It does get HealthKit, which would contradict our Watch companion's README. A paid team passes, also for a Developer ID download outside the store. Today's ad hoc signed Mac app cannot use iCloud | The capability tables |
| H2 | Apple's review guidelines forbid apps to store personal health information in iCloud. Gate 2 then fails for the App Store and for TestFlight with outside testers | No such sentence, or a written exception |
| H3 | Apple calls silent pushes best effort and advises a few per hour. One push per reading needs 720, 120 or 60 an hour at 5, 30 or 60 s, so push alone fails at all three | A documented allowance of 60 or more an hour |
| H4 | A Mac that also asks on a timer breaks no published limit, and usually shows a reading after 2 to 15 s. No end-to-end measurement will be found, so gate 3 stays open | A limit below 12 saves a minute, or a published timing |
| H5 | The Watch can save directly during a workout. The phone is not more reliable, since it adds a hop and cannot read Health data while locked. It stays necessary for desk readings, when no Watch app runs | CloudKit or its saves missing on watchOS, or published failure rates the other way |
| H6 | `CKSyncEngine` picks its own moments, which suits catching up and not live display. `NSUbiquitousKeyValueStore` and iCloud Drive are too small, too slow or missing on watchOS | Documented timing or availability |
| H7 | All fields fit in `encryptedValues`. Apple can still hold the keys unless the user has turned on Advanced Data Protection. Record names and save times stay visible to Apple | Apple's security guide |
| H8 | A save from each device bounds its clock against the server. The sum stays under 1 s on a normal connection and misses 100 ms. Without that exchange a slow clock and a late delivery look the same | No server time on records |
| H9 | 6 to 8 actions once and none per session, except starting the workout that any 5 s stream needs | A count from the documented prompts |
| H10 | No third-party app can start a blood oxygen measurement, so gate 9 fails | A documented call |

**Expected verdict.** No-Go for a free build. No-Go for other people while the rule in H2 stands. Conditional
Go for the owner's own devices under a paid membership, for comparison after a session and not for live
display. Rival (d) then looks best for other people.

### Decision rule

1. **Go** for a group of users needs gates 1 to 8 to pass for at least one way they can get the app.
2. **Conditional Go** needs gates 1, 2, 4, 6 and 8, and either 5 or a documented iPhone path. Any other
   gate that is not a pass becomes a named condition. Without gate 3 the use is limited to comparison afterward.
3. **No-Go** if gate 1, 2 or 6 fails for every way they can get the app.
4. Gate 9 only decides whether oxygen may be called a stream.
5. If gate 2 fails for other people, no reading goes through iCloud in a public release. Rival (d) is then
   checked against gates 1, 2 and 8, and nothing else is added to the scope.
6. If a Mac app can read synced Health data directly, stop designing a CloudKit stream and report that first.

### Evidence rules

- **Order of trust.** Apple's documentation, rules and security guide, read in full at the passage that carries
  the claim. Then answers signed by Apple staff. Then independent developers in English and Chinese who report
  something they observed themselves. A page that repeats Apple's text is not independent.
- **Timings count only with a described setup.** Anything else is listed as an anecdote.
- **Look as hard for exceptions as for the rule in H2.** I expect that rule, so a missed exception is the likelier mistake.
- **Stop** after four different searches per topic and language bring nothing new. Then write "not found", never "does not exist".
- Gates, limits and this rule do not change once the first page is open. Corrections are listed as corrections.
