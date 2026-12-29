import Combine
import SwiftUI
import HealthKit

@main
struct WatchReference: App {
    var body: some Scene {
        WindowGroup { ReferenceView() }
    }
}

private struct ReferenceView: View {
    @StateObject private var previews = PreviewSession()
    @StateObject private var relay = Relay()
    @State private var link = ""
    @State private var workout = false
    @Environment(\.scenePhase) private var phase
    private let timer = Timer.publish(every: 5, on: .main, in: .common).autoconnect()

    var body: some View {
        NavigationStack {
            List {
                if HKHealthStore.isHealthDataAvailable() {
                    Section {
                        if relay.active {
                            Button("Stop sharing", role: .destructive) { relay.stop() }
                            Text("\(relay.sent) eligible queued · \(relay.skipped) skipped")
                            if let latest = relay.latest {
                                HStack {
                                    Text("Newest sample age")
                                    Text(latest, style: .timer)
                                }
                            }
                        } else {
                            Picker("Source", selection: $workout) {
                                Text("Desk · Health sync").tag(false)
                                Text("Watch workout").tag(true)
                            }
                            SecureField("Paste private Mac pairing link", text: $link)
                            Button("Pair and share for 15 minutes") {
                                relay.start(link, workout: workout)
                                if relay.active { previews.setRelayActive(true) }
                                link = ""
                            }
                            .disabled(link.isEmpty || previews.loading)
                        }
                        if !relay.status.isEmpty { Text(relay.status) }
                        if relay.exclusions.total > 0 {
                            Text("Not sent: \(relay.exclusions.excluded) excluded · \(relay.exclusions.unknown) unknown")
                            ForEach(relay.exclusions.entries) { entry in
                                Text("\(entry.reason.label): \(entry.count)")
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        }
                    } header: {
                        Text("Live relay to Mac")
                    } footer: {
                        Text(workout
                             ? "Use your own Mac’s link. Start a real indoor walk on Watch after pairing. Keep this screen open. Stopping sharing ends the walk on the next Watch check or timeout. Confirm on Watch."
                             : "Trust only your own Mac’s link. Sends eligible Watch-attributed timestamps and BPM as Health syncs. Unknown and excluded readings are not sent; metadata checks do not guarantee sensor provenance. No workout. Gaps may reflect delayed sync, incomplete metadata or missing access. Keep this app open.")
                    }
                }
                Section {
                    Picker("Last", selection: Binding(
                        get: { previews.minutes },
                        set: { previews.selectMinutes($0) }
                    )) {
                        ForEach([1, 5, 10, 15], id: \.self) { Text("\($0) min") }
                    }
                    .pickerStyle(.segmented)
                    .disabled(relay.active)
                    if HKHealthStore.isHealthDataAvailable() {
                        Button("Read heart rate from Health") {
                            previews.read()
                        }
                        .disabled(previews.loading || relay.active)
                    } else {
                        Text("Health data is unavailable on this device.")
                    }
                } header: {
                    Text("Recent interval ending now")
                } footer: {
                    Text("Requests read access to heart rate only. Watch samples may arrive late or be sparse. Retry the same interval after sync.")
                }

                if previews.loading {
                    Section {
                        ProgressView("Reading samples…")
                        Button("Stop reading", role: .cancel) { previews.stop() }
                    }
                }
                if previews.failed {
                    Text("Couldn’t read Health data. Unlock your iPhone, check Health permissions and try again.")
                }
                if let preview = previews.preview {
                    Section {
                        Text("\(preview.interval.start.formatted(date: .abbreviated, time: .standard)) – \(preview.interval.end.formatted(date: .omitted, time: .standard))")
                        Text("\(preview.rows.count) eligible Watch-attributed samples")
                        if preview.rows.isEmpty {
                            Text("No eligible Watch-attributed data visible. Access may be off, metadata incomplete or sync pending.")
                        } else {
                            Text("Longest gap including interval edges: \(Int(preview.longestGap)) s")
                        }
                        if preview.exclusions.total > 0 {
                            Text("Not exported: \(preview.exclusions.excluded) excluded · \(preview.exclusions.unknown) unknown")
                            ForEach(preview.exclusions.entries) { entry in
                                Text("\(entry.reason.label): \(entry.count)")
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        Button("Retry same interval") { previews.retry() }.disabled(previews.loading || relay.active)
                        Button("Clear preview") { previews.clear() }
                    } header: {
                        Text("Last read · local time")
                    } footer: {
                        Text("Unknown and excluded readings stay out of CSV exports. Metadata checks do not guarantee optical sensor provenance.")
                    }
                    if let file = previews.shareFile {
                        Section {
                            ShareLink(item: file, preview: SharePreview("Watch heart rate CSV")) {
                                Label("Share CSV", systemImage: "square.and.arrow.up")
                            }
                            .id(file.id)
                        } footer: {
                            Text("Contains private health data. Choose AirDrop to your Mac or another trusted destination.")
                        }
                        Section("CSV preview · UTC") {
                            Text(Preview.header)
                            ForEach(preview.rows.indices, id: \.self) { index in
                                Text(preview.rows[index])
                            }
                        }
                        .font(.system(.footnote, design: .monospaced))
                    }
                }
            }
            .navigationTitle("Watch Reference")
            .onReceive(timer) { _ in relay.tick() }
            .onChange(of: relay.active) { _, active in
                previews.setRelayActive(active)
            }
            .onChange(of: phase) { _, phase in
                if phase == .background {
                    link = ""
                    previews.handleBackground()
                    if relay.active { relay.stop("Stopped in background.") }
                }
            }
        }
    }
}
