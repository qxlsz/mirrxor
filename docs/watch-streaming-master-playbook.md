# Watch & Wearable One-Setup Streaming Master Synthesis Playbook

> **Status:** Preregistration & Synthesis Plan (Pre-Inspection)
> **Base Commit:** `82d05c1` (`origin/main`)
> **Target Branch:** `qxlsz/sprint-watch-stream-playbook`
> **Core Question:** What is the fastest, grandmom-simple one-setup path to correlate Apple Watch, Oura Ring, BLE straps, and Android Health Connect with MirrXor webcam recordings?

---

## 1. Preregistered Synthesis Scope (8 Source Branches)

Before inspecting branch contents, we lock the target sources and reconciliation criteria for this master playbook:

1. `origin/qxlsz/sprint-watch-cloudkit-stream` (`0af0537`) — iCloud CloudKit & iCloud Keychain evaluation.
2. `origin/qxlsz/sprint-watch-bonjour-wc` (`fed9d0a`) — Bonjour + direct Watch HTTPS / WatchConnectivity evaluation.
3. `origin/qxlsz/sprint-watch-noxcode-bridges` (`f9f9dea`) — Zero-Xcode bridges (Apple Shortcut, Conduit, HealthSave, Health Auto Export) & lock-screen HealthKit behavior.
4. `origin/qxlsz/sprint-watch-distribution-path` (`38fd7ec`) — $0 Phase 1 vs $99/yr Apple Developer distribution, App Review IRB / study wording traps, TestFlight constraints.
5. `origin/qxlsz/sprint-watch-ble-continuity` (`c6a897a`) — macOS HealthKit absence, Chrome Web Bluetooth `0x180D`, and Watch-only App Store BLE `0x180D` broadcast refutation.
6. `origin/qxlsz/sprint-watch-clock-drift` (`1f12d83`) — Wall-clock skew, outlier phone clocks, and Apple Watch optical PPG physiological/algorithmic lag vs ECG/strap.
7. `origin/qxlsz/sprint-android-oura-bridges` (`625896a`) — Android Health Connect & Oura Ring API / export bridges and legal/terms constraints.
8. `origin/qxlsz/sprint-google-health-web-api` (`84b0311`) — Google Health API v4, `DataSource` provenance, test-user tier vs CASA audit costs.

---

## 2. Planned Playbook Structure

- **Executive Recommendation:** Single clear decision answering the owner's core question across Apple Watch, Oura Ring, BLE straps, and Android Health Connect.
- **Unified 8-Route Comparison Matrix:** Columns covering Route/Branch, Setup Taps, Cost, Live vs Post-Session, Cadence, Locked-Phone Behavior, `[start, end]` + Watch/Oura Provenance, Legal/Terms Gates, and Final Verdict.
- **Grandmom-Simple Phase 1 ($0 Today) Architecture:** End-to-end UX, data flow, failure modes, and mitigations requiring zero Apple Developer fee and zero App Store review wait.
- **Phase 2 ($99/yr Apple Developer) Architecture:** Upgraded distribution, notarized Mac app / companion / native Watch path, App Review compliance guardrails, and trigger criteria for graduating from Phase 1.
- **Clock Alignment, Lag & Ground-Truth Validity Rules:** Actionable recording protocol rules (steady-state vs post-exertion, NTP/skew detection, `[start, end]` interval matching, provenance tagging).
- **Exact 3-Test Physical Hardware Bench Plan:** One short session on the owner's Mac + iPhone + Apple Watch testing:
  - Test A: Watch BLE `0x180D` broadcast -> Chrome Web Bluetooth.
  - Test B: Apple Shortcut Watch-to-iPhone sync delay & lock-screen behavior.
  - Test C: ECG/chest strap vs Apple Watch optical lag & clock-skew calibration.
- **Contradictions Resolved Table:** Explicit side-by-side resolution of every cross-branch and repo-baseline conflict with authoritative evidence citations.

---

## 3. Preregistered Contradiction-Resolution Checklist

Items explicitly slated for verification and cross-reconciliation during inspection:

- [ ] **Watch BLE `0x180D` broadcast capability:** Reconcile `fed9d0a` (`sprint-watch-bonjour-wc` closed-BLE claim) against `c6a897a` (`sprint-watch-ble-continuity` live watchOS `0x180D` refutation) and verify exact OS/app constraints.
- [ ] **Repo baseline `watch_reference/README.md` vs distribution/entitlement findings:** Reconcile free-team HealthKit provisioning/signing assumptions in `origin/main` against `38fd7ec` and `f9f9dea`.
- [ ] **Existing `docs/wearables.md` / `docs/watch-sync/` vs sprint findings:** Check for stale claims on CloudKit, Oura API terms, Health Auto Export end-time fidelity, or Google Fit vs Google Health API v4.
- [ ] **Live SpO2 vs Live HR vs Background SpO2:** Reconcile what is actually streamable live vs post-session across Watch BLE, Bonjour/HTTPS, Shortcuts, and Oura.
- [ ] **Oura Ring API Terms & disclosure constraints:** Reconcile `625896a` (Oura API restrictions + Section 7(c) disclosure warning) with HealthKit/Health Connect indirect sync provenance.
- [ ] **Android Health Connect vs Google Health API v4:** Reconcile `625896a` and `84b0311` on zero-cost test cap (<=100 users), CASA audit cost/timeline, and `DataSource` provenance preservation.
- [ ] **Timestamp precision & sync latency:** Reconcile `1f12d83` (wall-clock skew, 1-in-10 phones >20 s off, 0-12 s Watch lag) with `f9f9dea` (Health Auto Export dropping end time, 10-min lock-screen HealthKit closure).
- [ ] **App Store / TestFlight / IRB wording rules:** Reconcile `38fd7ec` with `0af0537` (Guidelines 5.1.3(ii), 3.3.3(D), IRB triggers on "research study" copy, TestFlight study ban).
