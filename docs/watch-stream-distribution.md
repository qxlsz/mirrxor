# Getting MirrXor onto other people's devices

STATUS: plan locked, no answer yet. No web page was opened or searched before this commit.

## Plan, locked before browsing

Written December 29, 2026, from memory and this repository only. Read beforehand: the Watch companion at `7948771`,
the public Mac build at `1efceef`, the web dashboard at `8003662` and three sibling plans, `f385416`, `70e91d4` and
`ea338c3`. Results come in a later commit. They will not change this section, and any departure from it will be listed.

### Decision record

- **Claim and gap.** There is a way to put the Watch companion on someone else's iPhone, and a Mac app that opens with a
  double-click, which Apple's rules allow and a grandmother can follow. Nobody here has checked the rules. The repository
  even disagrees with itself. Our companion's README says a free account cannot sign HealthKit, two sibling plans expect
  that it can.
- **Closest rivals.** No app at all: the web dashboard with a Shortcut costs nothing and needs no signing. Among paid
  routes, direct installs on registered devices, which may avoid App Review altogether.
- **Value.** Tells the owner whether $99 a year buys something that $0 cannot, which wording to keep out of a store
  listing, and what to do first. A wrong answer costs a rejected app, a study that breaks a rule, or a fee for nothing.
- **Decisive evidence.** Apple's current rule text and capability tables, and first-hand rejections and approvals.
- **Bounds.** Reading only. No build, account, payment, upload, form, device or participant data, and no production
  code. Every result is "documented" or "reported", never "tested".

### Questions

1. What exactly does a free Personal Team allow, and what does the $99 membership add?
2. Which words, claims and missing parts get a HealthKit companion for research rejected under 5.1.3, 1.4.1 and related
   rules, and which pass? What must the app and the privacy policy contain?
3. What removes the unverified developer warning from `MirrXor-arm64.dmg`, what does it cost, and what is left on screen?
4. What is the ranking for Phase 1 ($0 today) and Phase 2 ($99 a year)?

### Premises in the assignment that will be tested, not assumed

The limit of three apps. The need for a USB cable. A public link that takes one tap. "Research study" as wording that
passes cleanly. A Mac app that opens with no extra click once it is notarized.

### Routes

| | iPhone and Watch | | Mac |
|---|---|---|---|
| D1 | Shortcut, no app of ours | M1 | Today's DMG, signed ad hoc |
| D2 | Free Personal Team from Xcode | M2 | DMG with Developer ID and notarization |
| D3 | Paid team, direct install on registered devices | M3 | Web dashboard, nothing to install |
| D4 | TestFlight, internal testers | M4 | Mac App Store |
| D5 | TestFlight, external testers by public link | | |
| D6 | App Store, unlisted | | |
| D7 | App Store, public | | |

### Gates

Each gate is **pass**, **fail** or **open**. Open means no source read here settles it, and never counts as a pass.

| Gate | Passes only if |
|---|---|
| G1 Allowed | Apple's text allows HealthKit on iPhone and Watch with that kind of signing |
| G2 No Mac needed | The person receiving it needs no Mac, cable or Xcode |
| G3 Lasts | It keeps working for 90 days after installation without an action by that person |
| G4 Participants | Apple's text lets a research participant have it. Judged apart for paid participants |
| G5 Grandmother | At most 10 actions from one link to a working app, no block that has to be lifted in Settings, nothing secret to type |
| G6 No review | Nothing from App Review stands between the build and the person |

An action is one tap, click, drag or typed value that Apple's instructions or our own code require. Cost, upkeep by the
developer and exposure of the developer's name are reported next to the gates.

### Hypotheses

| | Claim | Refuted by |
|---|---|---|
| **H1** | Time blocks the free route, not HealthKit. A Personal Team can sign HealthKit for iPhone and Watch | Apple's table withholding it |
| **H2** | Calling the app a research study makes review harder. 5.1.3 then asks for consent and ethics approval. A bridge for one's own readings has fewer duties | No such duty in the text, or first-hand approvals of study apps without it |
| **H3** | The camera estimate is the medical risk, not the Watch relay. A listing without camera BPM stays clear of the accuracy clause in 1.4.1 | A first-hand 1.4.1 rejection of an app that only shows Watch or Health readings |
| **H4** | One payment removes both the Mac block and the 7-day limit, and known people can be served without App Review | Apple documenting a review for direct or internal installs, or a block that survives notarization |

### Predictions

| # | Expected | Confidence | Refuted if |
|---|---|---:|---|
| P1 | Free accounts get HealthKit on iOS and watchOS, but no iCloud and no push | 85% | Apple's tables say otherwise on any of the three |
| P2 | An Apple page states 7 days for free profiles. The limit of 3 apps stands only in an error message or a staff post | 95%, 60% | No Apple page gives 7 days, or a current one gives the 3 apps |
| P3 | A cable is needed at most once, for pairing. Xcode on a Mac is needed every 7 days | 65% | Apple asks for a cable each time, or allows renewal without a Mac |
| P4 | TestFlight takes 10,000 external testers, a build lapses 90 days after upload, and the first external build is reviewed under the full guidelines | 95% | Any of the three differs |
| P5 | The public link is not one tap. A new tester installs TestFlight first and needs at least 4 taps | 85% | Apple's steps show fewer |
| P6 | Guideline 2.2 bars giving TestFlight builds in exchange for compensation, so D5 fails G4 for paid participants | 90% | The sentence is gone or exempts research |
| P7 | Internal testing for 100 people and direct installs on 100 iPhones and 100 Watches a year need no App Review | 90% | Apple documents a review for either |
| P8 | Unlisted needs a request and the normal App Review, refuses beta builds, and names research studies as a fitting use | 80% | Any of the three is missing |
| P9 | 5.1.3 still requires informed consent and approval by an independent ethics board for health research on people | 92% | The clause is gone or optional |
| P10 | 1.4.1 lists measurements that apps may not claim from device sensors alone. Blood pressure and blood oxygen are on it, heart rate is not | 85% | Heart rate is on the list, or the list is gone |
| P11 | At least 3 English and 3 Chinese first-hand rejections of HealthKit apps can be found. The commonest reason is a listing or interface that does not mention HealthKit, not a medical claim | 65% | Fewer are found, or medical claims are as common |
| P12 | At least one health app was refused because a person, not an organization, submitted it | 75% | None is found within the search limit |
| P13 | HealthKit needs no entry in the privacy manifest. Our source calls at least one API that does, and uploads without it are refused | 90%, 60% | HealthKit is on Apple's list, or our source calls none |
| P14 | Readings that go only to the user's own Mac count as "Data Not Collected" on the privacy label | 75% | Apple's definition covers them |
| P15 | An individual member's legal name is shown in the store and in the Developer ID signature | 95% | Apple lets individuals use another name |
| P16 | Since macOS 15, Control-click no longer opens an unnotarized app. The first instruction in our first-run note then fails on every macOS we support | 92% | Apple documents that it still works |
| P17 | Notarization needs a Developer ID certificate and so the paid membership or a fee waiver. Each upload is free | 97% | A free certificate or a fee per upload |
| P18 | A notarized app still asks once whether to open a download from the internet. No visit to Settings is needed | 90% | Apple documents no question at all, or a visit to Settings |
| P19 | The hardened runtime closes the camera to our app until a camera entitlement is added | 85% | Apple documents that the usage text is enough |
| P20 | At least one rule that matters here changed in 2026 | 75% | Nothing dated 2026 affects a route |

**Expected ranking.** Phase 1: web dashboard with the Shortcut, then the free Xcode build for the owner alone. Phase 2:
notarized DMG first, then direct installs for known people, TestFlight for unpaid volunteers, unlisted, and the public
store last.

### Decision rule

1. **Phase 1** uses only $0 routes. Rank those that pass G1 to G4 by the number of actions. A route that fails G2 or G3
   may be named for the owner alone.
2. **Phase 2** is ranked for each audience: the owner, up to 100 known people, unpaid strangers, paid participants, and
   everyone. Take the route that passes G1 and G4 with the least review, then the fewest actions.
3. **Pay** only if notarization is the sole documented way for a downloaded DMG to pass G5, and somebody besides the
   owner needs the Mac app or the companion. Otherwise stay at $0.
4. **Wording** is called safe only if it agrees with the rule text and a live listing or first-hand approval uses it.
   Without that it is called untested. No wording is offered to get around a rule.
5. Where a premise and Apple's text conflict, Apple's text wins and the summary says so first.

### Evidence rule

- **A** is Apple's own text, opened during this sprint: rules, help pages, documentation, or a post by Apple staff.
  **B** is a first-hand report, in which the author quotes Apple's message or describes their own app. **C** is anything
  else, and only a lead.
- "Allowed" and "forbidden" need A. "Gets rejected" and "gets approved" need B with a date and a guideline number.
  A page that repeats Apple's text is not independent evidence.
- Rejections reported online are a biased sample. They show what can happen, not how often.
- Look as hard for approvals as for rejections. I expect H2, so a missed counterexample is the likelier mistake.
- Every cited page is opened live. Its own date is noted where it shows one. Search summaries and memory are leads.
- Stop after four different searches per topic and language bring nothing new. Then write "not found".

**Search plan.** Apple: the App Review Guidelines, membership and capability tables, TestFlight, unlisted and ad hoc
help pages, HealthKit privacy rules, privacy manifest and label rules, Developer ID, notarization and Gatekeeper pages,
and news from 2026. English: developer forums, GitHub, Stack Overflow and developer blogs. Chinese: Juejin, CSDN, Zhihu,
V2EX, Cnblogs and SegmentFault, combining 审核被拒, 健康数据, 医疗, 伦理审查, 个人开发者, 免费证书, 公开链接, 不公开列出,
隐私清单 and 公证 with the guideline numbers and API names.

**Prior exposure.** These predictions are not blind. I know these rules in general from before, and the sibling plans
state their own guesses about free signing. Both are leads, and each point is checked again at the source.
