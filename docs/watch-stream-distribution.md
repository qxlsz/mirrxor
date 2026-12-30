# Getting MirrXor onto other people's devices

STATUS: finished December 29, 2026. Reading only. Nothing was built, signed, paid for, uploaded or installed, so every
statement here is documented or reported by others, never tested. The [plan](#plan-locked-before-browsing) was pushed as
[328f992](https://github.com/qxlsz/mirrxor/blob/328f992/docs/watch-stream-distribution.md) before the first search and
has not changed.

## Short answer

1. **Today, for $0: the web dashboard and the signed Shortcut.** Neither goes through App Review, and nobody needs an
   account. The free Xcode build is for the owner's own iPhone and Watch only. Apple's license does not let a free build
   go onto a relative's or participant's phone.
2. **Pay the $99 when somebody else has to open `MirrXor.app`.** Notarization is the only documented way to remove the
   block. The same fee covers the iPhone app.
3. **After that a double-click works, plus one click on Open.** macOS asks once about every app from the internet. There
   is no visit to Settings and no password.
4. **Do not list the app as a research study without ethics approval.** Apple then asks for the approval and the consent
   form. An app that sends people their own readings has fewer duties, and such apps are on sale.
5. **TestFlight is for testing the app, not for running a study.** The license forbids other uses, and the guidelines
   forbid paying testers. A study belongs in the unlisted App Store.
6. **Two of our own instructions are wrong today.** See [Fix now](#fix-now).

## Ranking

### Phase 1: $0, today

| | Route | For | Actions | What to know |
|---|---|---|---:|---|
| 1 | [Web dashboard](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/README.md) | Anyone | 4 | Camera only. Nothing to install, so no warning |
| 2 | [Signed Shortcut](https://github.com/qxlsz/mirrxor/blob/adadbb6/README.md#one-scan-apple-watch-sync) | People with an iPhone and Watch | 6, then 1 per sync | Not live. Our server can read what it sends |
| 3 | Today's DMG, with corrected instructions | People who can handle System Settings and a password | 13 | Fails the grandmother test |
| – | Free Xcode build | The owner alone | Many | Has to be rebuilt every 7 days |

Rank 2 is only about getting it onto a phone. Whether its readings arrive in time is still open, see the
[Shortcut brief](https://github.com/qxlsz/mirrxor/blob/f9f9dea/docs/watch-stream-noxcode-bridges.md). That brief also
covers free store apps that send live heart rate over Bluetooth without an app of ours.

**If you can sit down with grandmom,** do the Settings step for her once. macOS [remembers the exception][gate-guide] and
later double-clicks work.

### Phase 2: $99 a year

By rule 3 of the plan the answer is **pay**. Notarization is the only documented way past the block, and the assignment
names a grandmother who should open the app. If the web dashboard is enough for her, that reason falls away.

| For | Take | Apple's review | Runs for | What to know |
|---|---|---|---|---|
| Everyone with a Mac | **Notarized DMG** | [Automatic scan, "not App Review"][notarize] | No end found | Do this first |
| The owner | **TestFlight, internal** | None | 90 days from upload | Needs no Developer Mode |
| People the owner knows and can visit | **Direct install** on registered devices | None | [Up to a year][tn3125] | Needs a Mac on the spot. For people far away, invite them to TestFlight by email |
| Unpaid volunteers who test the app | **TestFlight, public link** | First build | 90 days from upload | Upload the next build in time |
| Study participants, paid or not | **App Store, unlisted** | Full | No end once installed | Ethics approval and consent come first |
| Everyone | **App Store, public** | Full | No end once installed | Last. Same rules, more attention |

Apple [aims][review-time] to finish half of all reviews within 24 hours and 90 percent within 48.

**Order of work**

1. Decide who signs up, [a person or an organization](#person-or-organization). Apple can convert an account later, but a
   published legal name stays known.
2. Notarize the DMG ([section 3](#3-the-mac-app-without-the-warning)).
3. Close the gaps in [the list for the companion](#what-the-app-must-have-and-what-ours-has).
4. Ask App Review in one of its [30-minute video calls][call] whether a heart rate bridge counts as health research or as
   a regulated field. They give advice, not approval.
5. Then own devices, volunteers, a study if there is one, and the public store.

### Fix now

Documentation only. I changed none of these, because this sprint may not touch other files.

- [`mac_app/README-First-Run.txt`, line 4](https://github.com/qxlsz/mirrxor/blob/adadbb6/mac_app/README-First-Run.txt)
  says to right-click and choose Open. That stopped working in [macOS 15][gate-news], the oldest version we support.
  What works: double-click, **Done**, System Settings, Privacy & Security, **Open Anyway** within about an hour, password.
- [`watch_reference/README.md`, lines 33 and 208](https://github.com/qxlsz/mirrxor/blob/adadbb6/watch_reference/README.md#3-signing-prerequisites-for-physical-iphone--apple-watch)
  say a free team cannot sign HealthKit. Apple's table, which the README cites, says it can. The
  [iCloud brief](https://github.com/qxlsz/mirrxor/blob/0af0537/docs/watch-stream-cloudkit.md) found the same.
- The website has no privacy policy and no contact address. Every paid iPhone route needs a policy, and a study needs a
  contact person.

## Decision matrix

The gates are defined [in the plan](#gates).

| Route | G1 allowed | G2 no Mac needed | G3 lasts 90 days | G4 participants | G5 grandmother | G6 no review | Actions | Cost |
|---|---|---|---|---|---|---|---:|---:|
| D1 Shortcut | yes | yes | yes, no expiry found | yes | yes | yes | 6 | $0 |
| D2 Free Xcode build | yes | no | **no**, 7 days | **no**, own devices only | no | yes | many | $0 |
| D3 Direct install | yes | no | yes | only people "affiliated with" the member | no | yes | many | $99 |
| D4 TestFlight, internal | yes | yes | **no**, 90 days from upload | **no**, members of the organization | owner only | yes | 10 | $99 |
| D5 TestFlight, public link | yes | yes | **no**, 90 days from upload | testers yes, study **no**, paid **no** | yes, at the limit | **no**, first build | 10 | $99 |
| D6 App Store, unlisted | yes | yes | yes | yes, with ethics approval | yes | **no** | 6 | $99 |
| D7 App Store, public | yes | yes | yes | yes, with ethics approval | yes | **no** | 6 | $99 |
| M1 DMG today | – | – | yes | yes | **no**, Settings and password | yes | 13 | $0 |
| M2 DMG, notarized | – | – | yes | yes | yes | yes | 7 | $99 |
| M3 Web dashboard | – | yes | yes | yes | yes | yes | 4 | $0 |
| M4 Mac App Store | – | – | yes | yes, with ethics approval | yes | **no** | 5 | $99 |

- **Counting.** Documented minimum on a first run, permission prompts included. The phone may ask for more. *Dashboard:*
  link, Start, Allow, camera. *Shortcut:* install code, open file, Add Shortcut, sync code, Health, connection. *DMG
  today:* download, open, drag, double-click, Done, Apple menu, System Settings, Privacy & Security, Open Anyway,
  password, OK, Start, camera. *Notarized:* the first four, Open, Start, camera. *TestFlight:* get TestFlight, confirm,
  link, Accept, Install, details page, install on Watch, open, choose heart rate, Allow. *App Store:* link, Get, confirm,
  open, choose heart rate, Allow.
- **One gap of our own.** The phone app asks for a private link to be pasted when it pairs with the Mac. By the plan that
  alone fails G5 for D4 to D7. The QR code of the web dashboard avoids it. The
  [Bonjour brief](https://github.com/qxlsz/mirrxor/blob/fed9d0a/docs/watch-stream-bonjour-wc.md) shows how to drop it.
- **G4 on the web, in Shortcuts and for the DMG** means that no Apple rule stands in the way. Apple lets
  ["anyone"][shortcut-share] run a shared Shortcut, and Mac apps may be passed on
  [without a paid agreement][xcode-sla] (section 2.4). Privacy law and research ethics were not checked.

## 1. Signing: what $0 and $99 buy

| | Free Personal Team | $99 membership |
|---|---|---|
| HealthKit on iPhone and Watch | **Yes**, in Apple's tables for [iOS][cap-ios] and [watchOS][cap-watch]. A [Watch project](https://github.com/MomentSeeker/stress_watch) says it works | Yes |
| iCloud, push, TestFlight, stores, notarization | No | Yes. Readings still [may not go through iCloud](https://github.com/qxlsz/mirrxor/blob/0af0537/docs/watch-stream-cloudkit.md) |
| Whose devices | **Your own**, for testing or ["personal, non-commercial use"][xcode-sla], or a fellow developer's for testing (sections 2.2 and 2.4) | Your own, affiliated people, testers, store customers |
| How long a build runs | [7 days][account], then rebuild and reinstall | Direct up to a year, TestFlight 90 days, store without end |
| Numbers | [3 apps per device, 3 devices, 10 App IDs][account] | [100 iPhones and 100 Watches a year][devices], [10,000 outside testers][tf] |
| USB cable | Not from [iOS 27][hub] on, pairing works over Wi-Fi. Before that, once | Same |
| Xcode on a Mac | Every 7 days | Only for the developer, except direct installs |
| Name others can see | None | Legal name of the person or organization |

- **An iPhone and its Watch use two of the three free devices.**
- **Developer Mode** is needed on phone and Watch for free builds and direct development builds: a switch in Settings, a
  restart and a passcode ([Apple][devmode]). TestFlight and the store do not need it.
- **On a personal membership internal testing ends at 51 people, not 100.** App Store Connect lets a person add
  [only 50 users][asc-users].
- **A new membership is slow with devices.** The first 10 work at once, numbers 11 to 100 take
  [24 to 72 hours][device-wait]. Direct installs must reach Apple [at first launch][ppq].
- **If the membership ends,** released Mac apps can [still be downloaded and run][devid]. Store apps
  [keep working where installed][renewal] but cannot be downloaded. So one paid year is enough for one lasting DMG.

### Person or organization

Both cost $99. [Nonprofits, accredited schools and governments][waiver] can ask for a waiver, individuals cannot.

| | Person | Organization |
|---|---|---|
| Public name | [Legal name as seller, no alias][enroll]. It also stands in the signature of the Mac app, as in this [developer's test](https://flaviocopes.com/macos-open-anyway/) | The organization's legal name |
| Needs | Identity check | Legal entity, D-U-N-S number, website, work email on its domain |
| Health apps | Can be refused. [5.1.1(ix)][r511] wants regulated services submitted by a legal entity "and not by an individual developer" | Not touched by this rule |

Refusals of this kind are real but uneven. A scale app was [refused on June 8, 2026](https://github.com/stormychel/LibreBase/issues/33)
and was still blocked in November. Yet of 20 store apps I found that export Health data or send out live heart rate, 14
are sold under a person's name. So is a [blood pressure app](https://apps.apple.com/us/app/id6752661389).

**Recommendation:** use an organization if one exists. Otherwise sign up as a person, knowing that the legal name
becomes public.

## 2. App Review for the companion

### Rules that decide

- **Is it a study?** Apps "conducting health-related human subject research" need consent and "approval from an
  independent ethics review board" ([5.1.3][r513]). Apple's new help guide lists what it typically asks for: "Ethics
  Review Board or Institutional Review Board (IRB) approval; human research consent form" ([App Review Help][complete]).
- **Is it medical?** Accuracy claims need disclosed data and methods, and "if the level of accuracy or methodology cannot
  be validated, we will reject your app" ([1.4.1][r141]). Measuring blood pressure, body temperature, blood glucose or
  blood oxygen "using only the sensors on the device" is not permitted. Heart rate is not on that list.
- **Who may use the readings?** Never advertising, marketing or data mining ([5.1.2(vi)][r512], [5.1.3(i)][r513]). Never
  sold. A third party may get them only with express consent, and only to provide a health or fitness service or for
  medical research ([HealthKit][hk-privacy], [license 3.3.3(H)][license]).
- **What is TestFlight for?** Not for "purposes that are not related to improving the quality, performance, or usability"
  of the app ([license 7.4][license]), and never "in exchange for compensation of any kind" ([2.2][r22]).
- **What is unlisted for?** Apple names "research studies" as a good fit ([Apple][unlisted]). It takes a request, a
  finished app and the full review. Anyone who has the link can install it.
- **New since March 26, 2026.** New apps in Health & Fitness or Medical must [state whether they are a regulated medical
  device][meddev] to be sold in the EEA, UK or US, and the store page shows the answer. None of the six signs on Apple's
  help page fits MirrXor, so the answer looks like No. That is my reading, not legal advice.

### Words

| Avoid | Why | Use instead | Already on sale with it |
|---|---|---|---|
| "Research study", "participants", "research only" | Opens the ethics question in 5.1.3 | "Exports go only to destinations you configure yourself" | [Health Export](https://apps.apple.com/us/app/id6790231312) |
| "Experimental", "unvalidated", "beta", "demo" | 2.2 sends betas to TestFlight. [Unlisted][unlisted] declines them | Finish it first, then say what it does | – |
| "Accurate", "clinical", "medical-grade" | 1.4.1 wants proof | "A fitness tool, not a medical device" | [HeartTX](https://apps.apple.com/us/app/id6825348767) |
| Oxygen or blood pressure from a camera | Named in 1.4.1 | Say the camera cannot measure them | [FaceVital](https://apps.apple.com/us/app/id6813791710) |
| "Apple Health" in the name or subtitle | [Refused under 5.2.5](https://github.com/stormychel/LibreBase/issues/31) | "Apple Health" in the description and next to its data | [StudyAtrium](https://apps.apple.com/us/app/id6825451536) |

**Wording does not change what the app is.** If MirrXor collects other people's readings to learn something about people,
it is a study, whatever the listing says. Our own site matters too. The home page says
["Experimental · research only"](https://github.com/qxlsz/mirrxor/blob/adadbb6/webapp/public/index.html#L37) and
"Unvalidated research build". A reviewer who follows the link from a wellness listing would read the opposite there. The
Faiya developer below rewrote a privacy policy for that reason.

**A description that fits the local network version.** Its claims have counterparts in the live listings above, but
nobody has submitted this text.

> Sends heart rate from your Apple Watch to a computer you choose, over your own network. Works with Apple Health. With
> your permission the app reads heart rate and sends its value and time. We receive nothing. The optional Watch app
> starts a short workout session for continuous readings and discards it when you stop. Health may still keep the
> samples. This is a fitness tool, not a medical device. It does not diagnose or treat anything. Ask a doctor before
> making medical decisions.

### What the app must have, and what ours has

Ours means `main` at `adadbb6`.

| Needed | Source | Ours |
|---|---|---|
| Privacy policy in the listing and in the app: data, uses, retention, deletion, withdrawal | [5.1.1(i)][r511], [HealthKit][hk-privacy] | **Missing** |
| Purpose text for every permission, naming the use | [5.1.1(ii)][purpose] | Good |
| HealthKit entitlement no wider than needed. Clinical records [may be refused][hk-setup] when unused | [HealthKit][hk-setup] | Good. Phone and Watch carry only `com.apple.developer.healthkit` |
| `NSHealthUpdateUsageDescription`, even if the app only reads | One app was [refused at upload](https://github.com/jnnabugwu/steady/pull/108) (ITMS-90683) | **Missing on the phone,** and our [`preflight.py`](https://github.com/qxlsz/mirrxor/blob/adadbb6/watch_reference/preflight.py#L476) forbids it |
| "Apple Health" named wherever its data appears | [2.5.1][r251], cases below | Partly. The app says "Health" |
| Any screen of ours before the Health prompt: one button, "Continue" or "Next" | [Design guide][hig-privacy], cases below | **At risk.** The Watch app offers Cancel just before its first Health prompt |
| Sample data for reviewers without a Watch, and a filmed video, "not a screen recording", of the devices pairing | [App Review Help][complete] | **Missing** |
| Some use without our other app | [4.2.3(i)][r423] | Good. It reads and exports recent heart rate alone |
| Workout session only for a feature the user sees | [2.5.4][r254] | Good, though one app had to [remove its session](https://github.com/drewmanley16/piclr/pull/121) |
| Reminder to ask a doctor, sources for any health statement | [1.4.1][r141], cases below | **Missing in the app** |
| Privacy label | [Apple counts][label] only data that we or our partners can access | "Data Not Collected" fits the local network path. Anything our server can read must be declared |
| `PrivacyInfo.xcprivacy` | [Required reasons][reasons] apply to five groups of functions. HealthKit is not among them | Nothing to declare today. Our code uses none of them. Adding `UserDefaults` would change that |
| Built with Xcode 26 or later | [Since April 28, 2026][upcoming] | This Mac has only the Command Line Tools |
| For a study: consent that states nature, purpose, duration, procedures, risks, benefits, confidentiality, contact and withdrawal, plus proof of ethics approval | [5.1.3(iii), (iv)][r513] | **Missing** |

**Consent and the Health prompt pull in opposite directions.** A study needs a way to say no. Apple wants no way out on
the screen before its prompt, except when "needed to obtain a legal consent" ([design guide][hig-privacy]). So put study
consent on its own earlier screen, then one neutral screen, then the prompt.

### What happened to others

These are developers' own reports. They show what can happen, not how often.

| Date | App | Rule | Apple's objection | Outcome |
|---|---|---|---|---|
| Mar 2022 | [Smart bed](https://www.jianshu.com/p/8df30774f80b), Chinese | 1.4.1 | Heart and breathing rate from the maker's own bed. Asked for clearance and a study | Hid every health function |
| May 2022 | [HealthKit app](https://www.jianshu.com/p/fc989db11464), Chinese | 2.5.1 | HealthKit not named in listing and interface, several times | Author lists what to add |
| Nov 2024 | [HealthKit left in the binary](https://www.cnblogs.com/zhangyouwu/p/18565657), Chinese | 2.5.1 | No health feature | Removed it |
| Feb 2025 | [Sleep report](https://juejin.cn/post/7470078930806587444), Chinese | 1.4.1 | "connects to external medical hardware". Saying it was not medical did not help | Booked the video call. No result given |
| Jun 2026 | [Agent app](https://www.v2ex.com/t/1222108), Chinese | 2.5.1 | Use of HealthKit unclear, then "还不够显著", still not visible enough | **Approved** after adding an Apple Health menu |
| Jun 2026 | [LibreBase](https://github.com/stormychel/LibreBase/issues/33), smart scale | 5.1.1(ix), 5.2.5, 2.1 | Must be an organization, "and not as an individual". Video of the hardware missing | Still blocked on Nov 22 |
| Jul 2026 | [Faiya](https://github.com/Muheng1992/hyfai-privacy-policy/pull/2), **face scan** for heart rate, blood pressure and oxygen | 1.4.1, 2.1 | Medical function without clearance, questions about face data | Removed every measurement |
| Aug 2026 | [Pickleball app](https://github.com/drewmanley16/piclr/pull/121) with Watch workout | 2.5.1, twice | Workout session without a fitness feature. HealthKit not visible | Removed HealthKit |
| Oct 2026 | [Atria](https://github.com/adidshaft/atria/issues/72), reads a WHOOP strap | 1.4.1, 2.1, 2.5.1, 2.5.4, 5.2.1 | Medical papers and the strap maker's permission | Waiting at last update |
| Oct 2026 | [App for a user's own server](https://github.com/promptclickrun/bighelp/issues/305) | 2.5.1, 2.1 | Health not a main feature. Reviewer could not connect | Removed HealthKit |
| Nov 2026 | [StudyAtrium](https://github.com/lukislp/studyatrium/pull/636) | 2.5.1 | Health data shown without naming Apple Health | **In the store** four days later |
| Nov–Dec 2026 | Six apps: [gym](https://github.com/karimloutfy-web/gym-app/pull/45), [sleep](https://github.com/sleepypod/ios/pull/103), [climbing](https://github.com/tpavay/AscendApp/pull/710), [Fuente](https://github.com/amalgamated-tools/fuente/pull/164), [BenchBite](https://github.com/Kaandroids/benchbite/pull/912), [OpenValens](https://github.com/nip10/openvalens/issues/293) | 5.1.1(iv) | Their own screen before the Health prompt said "Not now", "Skip", "Allow" or "Connect" | Neutral button that always leads on. The sleep app is [in the store](https://apps.apple.com/us/app/id6760955016) |

- **The commonest complaint is about the Health connection, not a medical claim.** Of 17 English HealthKit cases, 9 cite
  2.5.1 and 2 cite 1.4.1. All 3 Chinese HealthKit cases cite 2.5.1. The 17 are the six apps in the last row, LibreBase,
  the pickleball app, Atria, the server app, StudyAtrium, [Persona](https://github.com/nwverse/persona/issues/13118),
  [R3hab](https://github.com/adityaraj14/r3hab/pull/47), [Monday Quest](https://github.com/Cap-go/MondayQuest/pull/8),
  [OneBusAway](https://github.com/OneBusAway/onebusaway-ios/pull/1621),
  [DeuceMate](https://github.com/EMRahman/DeuceMate/pull/89) and an app built on a
  [study toolkit](https://github.com/carp-dk/research.package/issues/183).
- **The screen before the prompt is the newest trap.** All nine reports I found, six of them about Health, date from
  October 20 to December 15, 2026.
- **Both hardware letters under 1.4.1 ask for the same things:** clearance papers for the hardware, a report or
  peer-reviewed study, and sale only in cleared regions or a statement of where it is cleared. The 2025 letter also wants
  a doctor reminder in the description.

**The same idea is on sale.** [HeartTX](https://apps.apple.com/us/app/id6825348767), since November 2, 2026, "uses a
temporary workout session for continuous measurement and discards that workout when stopped". That is our Indoor Walk
design. [Pulsoid](https://apps.apple.com/us/app/id1194772720) and [HypeRate](https://apps.apple.com/us/app/id1537526153)
send live heart rate to a computer. [FaceVital](https://apps.apple.com/us/app/id6813791710) reads pulse with the front
camera. Another [face scan app](https://apps.apple.com/us/app/id6769608494) even advertises oxygen and blood pressure
trends, which 1.4.1 forbids. A listing proves that review let something through, not that it is allowed.

## 3. The Mac app without the warning

| | Today, signed ad hoc | Notarized |
|---|---|---|
| First double-click | ["Not Opened"](https://github.com/ContractorKeith/screen-cap/issues/128). Only **Move to Trash** and **Done** | ["Are you sure?"][gate-help] with **Open** |
| Then | System Settings, Privacy & Security, [**Open Anyway** within about an hour, login password][gate-guide] | Nothing |
| Right-click, then Open | [Gone since macOS 15][gate-news] | Not needed |
| Camera permission | Asked again after each update, because an ad hoc signature is [tied to one version][tn3127] | Remembered |

One developer ran [the same check on three builds](https://flaviocopes.com/macos-open-anyway/) in October 2026: ad hoc
"rejected", Developer ID without notarization "rejected", notarized "accepted".

**Price.** $99 a year. [Apple lists notarization as part of the membership][account] and names no fee per upload. It needs
a [Developer ID certificate][devid], which only the account holder can create. [98 percent of uploads][notary-cli] are done
within 15 minutes.

**Steps for `MirrXor-arm64.dmg`**

1. Choose the final bundle ID first. It is `local.mirrxor.pulse.public` now. macOS [recognizes an app][tn3127] by its
   signature and ID, so changing it later makes every Mac ask again.
2. In `Public.spec` give `EXE()` a `codesign_identity` and an `entitlements_file`. PyInstaller then
   [signs every library and turns on the hardened runtime](https://pyinstaller.org/en/stable/feature-notes.html#macos-binary-code-signing).
   Our pinned version also [adds the timestamp](https://github.com/pyinstaller/pyinstaller/blob/v6.22.3/PyInstaller/utils/osx.py#L430)
   that Apple requires.
3. **Put `com.apple.security.device.camera` in the entitlements file.** The hardened runtime [closes the camera][hardened]
   without it. One app then got [no prompt and no entry in Settings](https://github.com/PavanB9/gesture-guard/issues/1),
   and its developer named this as the likely cause.
4. Add further entitlements only if `--check` crashes. Avoid `disable-library-validation`, which brings
   [extra Gatekeeper checks][dlv].
5. In `Build-Public-DMG.command`, replace the test for `Signature=adhoc`, which would now stop the build. Then sign the
   image, run `xcrun notarytool submit --wait` and `xcrun stapler staple`. Take the SHA-256 last. Stapling changes the
   file, and our updater compares that hash.
6. Test as a stranger. Download it with Safari on a Mac that has never seen it. `spctl -a -vv` on the app must say
   `source=Notarized Developer ID`.

`notarytool` and `stapler` are already on the build Mac, so the DMG needs no full Xcode. The iPhone app does.

**What does not help at $0.** Homebrew casks [must pass Gatekeeper too](https://docs.brew.sh/Acceptable-Casks). AirDrop,
Mail and Messages [set the same flag](https://flaviocopes.com/macos-open-anyway/) as a browser. Removing the flag in
Terminal works, but it teaches people to switch off a protection. **The Mac App Store** would remove the warning too, but it
needs a sandbox, [no updater of our own][r245] and the full review.

## 4. How the plan held up

**The assignment's premises**

| Premise | Found |
|---|---|
| Three-app limit | True. The tighter limits are three devices and your own devices only |
| Needs a USB cable | Outdated since iOS 27 |
| Public link takes one tap | No. Seven actions to install, about ten to a working app |
| "Research study" passes cleanly | The opposite |
| No extra click once notarized | One click on Open remains |

**Hypotheses**

- **H1 held.** Time and the license block the free route, not HealthKit.
- **H2 held** on Apple's own text. I looked for a counterexample. In seven store searches 21 listings had
  study wording, 19 of them from organizations. Two are sold under a person's name ([one](https://apps.apple.com/us/app/id1470352738),
  [two](https://apps.apple.com/us/app/id1138100356)), and neither says whether an ethics board approved it.
- **H3 was too simple.** I found no readable report of a 1.4.1 refusal for an app that only shows Watch or Health
  readings. But two apps that showed heart and breathing rate from their makers' own hardware were refused without any
  camera, and camera pulse apps are on sale.
- **H4 was half right.** One payment removes both limits. Known people are spared App Review only if they are
  ["affiliated with"][license] the member (direct install) or belong to the organization (internal testing).

**Predictions.** 18 of 20 held.

- **Half wrong: P2 and P13.** Apple does state the three-app limit on a [help page][account]. And our source calls none of
  the functions that need an entry in the privacy manifest.
- **Held, with a surprise: P3, P6, P7, P11.** No cable at all from iOS 27. TestFlight is barred for unpaid studies too. 51
  internal testers on a personal membership. The screen before the prompt as a second common trap.
- **Held as written:** P1, P4, P5, P8, P9, P10, P12, P14, P15, P16, P17, P18, P19, P20.

**Ranking.** Phase 1 came out as expected. In Phase 2 internal TestFlight beats the direct install I expected for the
owner, because it takes fewer actions and no Developer Mode.

**Departures from the plan**

- Apple's developer forum and CSDN ask visitors to prove they are human, so I did not open their threads. One lead
  matters: a wellness app that measured heart rate and stress was reportedly
  [refused under 1.4.1](https://asoitis.com/app-review/guideline-1-4-1-health-medical-apps) in November 2025. If that app
  only showed Watch readings, H3 would fall.
- The signed Shortcut reached `main` during this sprint. I judged that version.
- Not ranked: the Enterprise program (employees only), custom apps through Apple Business or School Manager, other app
  marketplaces, where Apple applies the same health rules, and tools that re-sign apps.

## Limits

- **Nothing was tested.** Action counts and dialogs come from documents and other people's Macs, the newest stated version
  being macOS 26.6.2. Apple's macOS 27 release notes mention no change here.
- **Still open.** Whether App Review sees a heart rate bridge as health research or a regulated field (ask in the video
  call). Whether our PyInstaller app runs with the camera entitlement alone (first signed build). Whether the upload check
  really wants the second Health text from us (first upload).
- **The cases are a biased sample.** Rejected developers write more than approved ones, and many of the GitHub reports
  were drafted by coding agents.
- **This is not legal advice.** Whether MirrXor is a medical device or a study in law is for a lawyer and an ethics board.
  A place to start is the FDA's [general wellness guidance](https://www.fda.gov/media/90652/download) of January 6, 2026,
  which names monitoring pulse rate during exercise as an example.
- **Rules move.** Read here: guidelines of October 16, 2026, program license of October 29, 2026, Xcode agreement of June 8,
  2026.
- No second reader has reviewed this brief.

[account]: https://developer.apple.com/help/account/basics/about-your-developer-account
[asc-users]: https://developer.apple.com/help/app-store-connect/manage-your-team/add-and-edit-users/
[call]: https://developer.apple.com/help/app-review/before-submitting-for-review/app-review-appointment
[cap-ios]: https://developer.apple.com/help/account/reference/supported-capabilities-ios/
[cap-watch]: https://developer.apple.com/help/account/reference/supported-capabilities-watchos/
[complete]: https://developer.apple.com/help/app-review/before-submitting-for-review/complete-review
[device-wait]: https://developer.apple.com/help/account/reference/device-registration-updates
[devices]: https://developer.apple.com/help/account/devices/devices-overview
[devid]: https://developer.apple.com/help/account/certificates/create-developer-id-certificates
[devmode]: https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device
[dlv]: https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.cs.disable-library-validation
[enroll]: https://developer.apple.com/help/account/membership/program-enrollment
[gate-guide]: https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac
[gate-help]: https://support.apple.com/en-us/102445
[gate-news]: https://developer.apple.com/news/?id=saqachfa
[hardened]: https://developer.apple.com/documentation/xcode/configuring-the-hardened-runtime
[hig-privacy]: https://developer.apple.com/design/human-interface-guidelines/privacy
[hk-privacy]: https://developer.apple.com/documentation/healthkit/protecting-user-privacy
[hk-setup]: https://developer.apple.com/documentation/healthkit/setting-up-healthkit
[hub]: https://developer.apple.com/documentation/xcode/managing-your-simulated-and-physical-devices-in-device-hub
[label]: https://developer.apple.com/app-store/app-privacy-details/
[license]: https://developer.apple.com/support/terms/apple-developer-program-license-agreement/
[meddev]: https://developer.apple.com/help/app-store-connect/manage-app-information/declare-regulated-medical-device-status/
[notarize]: https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution
[notary-cli]: https://developer.apple.com/documentation/security/customizing-the-notarization-workflow
[ppq]: https://developer.apple.com/help/account/provisioning-profiles/provisioning-profile-updates
[purpose]: https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings
[r141]: https://developer.apple.com/app-store/review/guidelines/#1.4.1
[r22]: https://developer.apple.com/app-store/review/guidelines/#2.2
[r245]: https://developer.apple.com/app-store/review/guidelines/#2.4.5
[r251]: https://developer.apple.com/app-store/review/guidelines/#2.5.1
[r254]: https://developer.apple.com/app-store/review/guidelines/#2.5.4
[r423]: https://developer.apple.com/app-store/review/guidelines/#4.2.3
[r511]: https://developer.apple.com/app-store/review/guidelines/#5.1.1
[r512]: https://developer.apple.com/app-store/review/guidelines/#5.1.2
[r513]: https://developer.apple.com/app-store/review/guidelines/#5.1.3
[reasons]: https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api
[renewal]: https://developer.apple.com/help/account/membership/renewal
[review-time]: https://developer.apple.com/help/app-review/after-submitting-for-review/review-status
[shortcut-share]: https://support.apple.com/guide/shortcuts/share-shortcuts-apdf01f8c054/ios
[tf]: https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview/
[tn3125]: https://developer.apple.com/documentation/technotes/tn3125-inside-code-signing-provisioning-profiles
[tn3127]: https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements
[unlisted]: https://developer.apple.com/support/unlisted-app-distribution/
[upcoming]: https://developer.apple.com/support/upcoming-requirements/
[waiver]: https://developer.apple.com/help/account/membership/fee-waivers
[xcode-sla]: https://www.apple.com/legal/sla/docs/xcode.pdf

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
