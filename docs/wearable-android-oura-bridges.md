# Oura Ring and Android wearables in the browser

STATUS: plan locked, no answer yet. For this sprint, nothing was searched or opened on the web before this commit.

## Locked plan

Written December 29, 2026, from memory and this repository. Results come in a later commit and will not change
this section. Any departure from it will be listed as one.

### Decision record

- **Claim and gap.** The owner wants pulse readings from an Oura Ring or an Android watch compared with the webcam
  pulse on mirrxor.com, in the browser first. The dashboard can already [sign in to Oura after Stop](https://github.com/qxlsz/mirrxor/blob/8003662/webapp/lib/oura.mjs)
  and [open a Health Connect file](https://github.com/qxlsz/mirrxor/blob/8003662/webapp/public/correlation.js).
  Nobody here has checked how late an Oura reading arrives, where an ordinary user gets such a file, or what Google
  demands before a small Android app may read heart rate.
- **Closest rivals.** (a) Live heart rate over Bluetooth straight into Chrome, from a strap or a watch that broadcasts
  it. (b) The watch makers' own cloud services. Either could make both Health Connect and an app of ours unnecessary.
- **Value.** A pass names the next thing to build. A fail stops the dashboard from promising what the ring or the phone
  cannot send, and saves an Android app and its review. An open answer names the one measurement that settles it.
- **Decisive evidence.** Oura's live schema and its documented sync, Google's written rules, Android's own source code,
  and dated reports by independent users and developers.
- **Bounds.** Reading only. No account, device, purchase, app, participant data or production code. Results will say
  "documented" or "reported", never "tested". Public web addresses may be asked, without credentials, what they allow.

### Read before the lock

- **This repository.** The [wearables brief](wearables.md) already says that Oura measures daytime heart rate for one minute in
  every five, that its live check is a manual 10 s reading, that webhooks come about 30 s after a sync, and that
  oxygen is measured in sleep. Those lines are re-checked here, not trusted. Also read: the
  [cadence study](https://github.com/qxlsz/mirrxor/blob/12d471e/docs/wearables.md), whose Oura workout reading every 60 s has no source
  yet, and the web app at `8003662` and `e1e43b3`.
- **A sibling plan.** [`f385416`](https://github.com/qxlsz/mirrxor/blob/f385416/docs/watch-stream-noxcode-bridges.md) asks a short form of question 2 below. Its results were not out.
- **Memory.** The author knows these interfaces in general, up to October 2026. The predictions are therefore not blind.

### Questions

1. **Oura API v2, nothing installed.**
   - a. How often is heart rate measured at rest, by day, in a workout and in a live check, and which of these reach the API?
   - b. How long does a reading take from ring to phone to cloud to API?
   - c. Is oxygen one nightly average, or dated readings?
   - d. Do webhooks announce new heart rate?
   - e. What limits apply to users, requests and approval, and is a server needed?
2. **Android Health Connect.**
   - a. Can Chrome or an installed web page read it?
   - b. What gets the data out without sideloading, in which format, and how soon?
   - c. What does Google Play require of a small companion app: fee, forms, testing, account type, background reading?
   - d. Do the records keep ring, watch and typed values apart? What do Samsung, Pixel or Fitbit, Garmin and Oura really write?
3. **Roadmap.** Which route comes first for a live comparison, which for one after a session, and what should not be built?

### Routes

| | Route |
|---|---|
| R1 | Oura API v2, sign-in in the browser, read through MirrXor's server after Stop |
| R2 | The same, announced by a webhook |
| R3 | Oura API v2 from the page alone, without a server |
| R4 | Oura's own data export, opened in the page |
| R5 | A web page or installed web app reading Health Connect |
| R6 | Health Connect's own export file, opened in the page |
| R7 | Apps already on Google Play that export or forward Health Connect |
| R8 | A small MirrXor app on Google Play, first reading only while open, then with background reading |
| R9 | The same app outside Google Play |
| R10 | Rival (a): Bluetooth heart rate straight into Chrome |
| R11 | Rival (b): cloud services of Google or Fitbit, Garmin and Samsung |

### Gates

Each gate is **pass**, **fail** or **open**. Open never counts as a pass. The time limits are the dashboard's own.

| Gate | Passes only if |
|---|---|
| G1 Nothing to install | The user needs only a browser and the wearable's own app |
| G2 No sideload | Whatever must be installed comes from Google Play |
| G3 In time | **Live**: on the page within 10 s of the measurement, when the dashboard drops a reading. **After**: within 30 min of Stop, when it forgets the camera windows |
| G4 Dense enough | At least 3 readings dated inside a 5-minute session, the fewest from which the cadence study judges a pulse steady |
| G5 Dated | Every reading has its own time with a time zone, good to 1 s |
| G6 Named | Ring, watch and typed values can be told apart from the record alone |
| G7 Direct | No company except the wearable's maker and MirrXor's own host handles the readings |
| G8 Open to others | Any number of people can connect without an approval that MirrXor does not hold |

Oxygen is judged on its own. It passes only with dated readings taken while awake.

### Hypotheses

| | Claim | Refuted by |
|---|---|---|
| H1 | Oura can only describe a session afterward. It is too sparse and too late to judge a 20 s camera window | A documented stream, or awake readings less than 60 s apart in the API |
| H2 | The slow step for Oura is ring to phone, which no document bounds. The webhook delay is small beside it | A documented bound on that sync |
| H3 | Health Connect is an on-device store for Android apps. A browser gets it only as a file or through an app | A browser interface |
| H4 | For a small companion app the review, testing and account rules cost more than the code | Rules that ask for no more than the fee and one form |
| H5 | The writing app is always known. The device behind it is not | A rule that forces every writer to name the device |
| H6 | The only live path without an app goes around both Oura and Health Connect | A live path through either |

### Predictions

| # | Expected | Confidence |
|---|---|---:|
| P1 | The API's heart rate has a time, a value and a source, documented every 5 min, with no end time, ring or quality | 90% |
| P2 | Its source labels include workout and live, so both can turn up after a sync. No denser cadence is documented for them | 75% |
| P3 | `daily_spo2` gives one nightly average with a date, no time and no series | 92% |
| P4 | Heart rate is missing from the webhook types | 75% |
| P5 | Nothing bounds the sync from ring to phone, and sleep data waits until the user opens the app | 85% |
| P6 | An unapproved Oura app stops at 10 users. The limit is 5,000 requests per 5 minutes. Personal tokens are being withdrawn | 80% |
| P7 | Oura documents sign-in without a server, but its API does not let other websites read the answer | 65% |
| P8 | No browser interface to Health Connect exists | 97% |
| P9 | Health Connect's own export is a zipped SQLite file, at best daily, with app and device in it | 75% |
| P10 | At least one Google Play app sends Health Connect readings to an address the user sets. None is shown to do it within 10 s | 70% |
| P11 | Google Play asks for a reason per data type, a privacy policy, the data safety and health forms, and from new personal accounts 12 testers for 14 days | 85% |
| P12 | Google Play accepts an app like ours only from an organization's account | 45% |
| P13 | Background reading is a separate permission. An app opened after the session does not need it | 90% |
| P14 | The system sets the package name, so a writer cannot fake it. The writer fills in the device, and may leave it out | 85% |
| P15 | Watch apps write to Health Connect in batches, and no maker documents the delay | 80% |
| P16 | Chrome on Android and desktop can read a standard Bluetooth heart-rate broadcast. Garmin watches send one by themselves, Galaxy and Pixel watches do not | 65% |
| P17 | Google has a cloud interface for Fitbit and Pixel Watch heart rate with browser sign-in, denser than Oura's, behind a stricter review | 60% |
| P18 | On Android, Oura writes heart rate to Health Connect, no denser than its API | 65% |
| P19 | Verdict: Oura after a session and never live, no oxygen comparison, Health Connect by file first, and an app only if the file proves too slow | 75% |

A prediction without evidence either way stays open and is reported as open.

### Decision rule

1. **Live** may be said only of a route that passes G3 live. If none through Oura or Health Connect does, the page must
   not call either one live. If only a rival does, it ranks first for live comparison.
2. **Oura.** If R1 passes G1, G3 after, G5 and G7, recommend it for comparison after a session. If it fails G4, its
   readings may describe the session as a whole and must never label a single camera window.
3. **Android without our app.** Among routes that pass G2, G5, G6 and G7, take the fewest installs, then the fewest steps per session.
4. **Our own app.** Build it only if rule 3 finds nothing that reaches G3 after in at most 3 taps per session, and
   Google's published rules allow this use. Ask for background reading only if an app opened after the session is not enough.
5. **Oxygen.** Offer a comparison only if it passes its gate. Otherwise the page says that these devices give none.
6. **No-go.** If neither rule 2 nor rule 3 finds a route, keep the file import and promise nothing for these devices.

### Evidence rules

- **A** is a page, schema or source file from the owner of the platform, opened in this sprint, with its own revision
  date where it has one. **B** is an independent first-hand report, code or measurement in English or Chinese, dated and
  opened. **C** is anything secondhand or undated, and only a lead. Search summaries and memory are leads too.
- What an interface offers needs A. What happens in practice, such as delays and gaps, needs B, and two of them if A says otherwise.
- If the schema and the prose differ, both are reported. If sources conflict, the worse one is used for ranking.
- "Not found" is written after two different searches in each language. "Does not exist" needs an official list that would have named it.
- A cadence is how often a value is stored. A delay is how long until it can be read. They are never merged into one figure.

### Search plan

Oura's API documentation, live schema, help centre and terms. Android's Health Connect guides, reference pages, release
notes and source code. Google Play's policy and console help. Chrome's platform status and the Web Bluetooth
documents. Maker pages from Samsung, Google or Fitbit, and Garmin. Then independent evidence in English (GitHub issues and code, forums,
developer posts) and Chinese (CSDN, Juejin, Zhihu, V2EX, SSPAI, GitHub and Gitee, combining Oura 戒指, 健康连接, 心率,
同步 延迟, 血氧, 心率广播, 蓝牙, 谷歌 应用 审核 with the interface names). Stop when each gate has evidence, or when two different searches in
each language bring nothing new.
