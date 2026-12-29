import Combine
import SwiftUI
import HealthKit
#if os(iOS) && !targetEnvironment(macCatalyst)
import VisionKit
import AVFoundation
#endif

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
    @State private var browser = false
    @State private var scanning = false
    @State private var scanError = false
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
                            Picker("Destination", selection: $browser) {
                                Text("Mac").tag(false)
                                Text("Web dashboard").tag(true)
                            }
                            .onChange(of: browser) { _, _ in
                                link = ""
                                scanError = false
                            }
                            if browser {
                                webControls
                            } else {
                                SecureField("Paste private Mac pairing link", text: $link)
                            }
                            Button(browser ? "Share with browser for up to 15 minutes" : "Pair and share for 15 minutes") {
                                relay.start(link, workout: workout, browser: browser)
                                if relay.active { previews.setRelayActive(true) }
                                link = ""
                            }
                            .disabled(link.isEmpty || previews.loading || (browser && WebPairing(link) == nil))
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
                        Text("Live relay")
                    } footer: {
                        if browser {
                            Text("Use only your own dashboard. Sharing sends encrypted Watch BPM and measurement times to that browser. Anyone with the link could read or send data. Keep this screen open. Stop here or close the dashboard.")
                            if workout {
                                Text("Start a real indoor walk on Watch after pairing. Confirm the walk stops on Watch.")
                            }
                        } else {
                            Text(workout
                             ? "Use your own Mac’s link. Start a real indoor walk on Watch after pairing. Keep this screen open. Stopping sharing ends the walk on the next Watch check or timeout. Confirm on Watch."
                             : "Trust only your own Mac’s link. Sends eligible Watch-attributed timestamps and BPM as Health syncs. Unknown and excluded readings are not sent; metadata checks do not guarantee sensor provenance. No workout. Gaps may reflect delayed sync, incomplete metadata or missing access. Keep this app open.")
                        }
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
            .onReceive(timer) { _ in
                relay.tick()
                if browser, !link.isEmpty, WebPairing(link) == nil {
                    link = ""
                    scanError = true
                }
            }
            .onChange(of: relay.active) { _, active in
                previews.setRelayActive(active)
            }
            .onChange(of: phase) { _, phase in
                if phase == .background {
                    link = ""
                    scanning = false
                    previews.handleBackground()
                    if relay.active { relay.stop("Stopped in background.") }
                }
            }
        }
    }

    @ViewBuilder private var webControls: some View {
        if WebPairing.trustedOrigins.isEmpty {
            Text("Web pairing is disabled. Configure WEB_RELAY_HOST in the iPhone build.")
        } else {
            #if os(iOS) && !targetEnvironment(macCatalyst)
            Button("Scan dashboard QR") {
                link = ""
                scanError = false
                scanning = true
            }
            .sheet(isPresented: $scanning) {
                NavigationStack {
                    QRScanner { result in
                        guard scanning, phase == .active else { return }
                        scanning = false
                        if let result, WebPairing(result) != nil { link = result }
                        else { scanError = true }
                    }
                    .navigationTitle("Scan dashboard QR")
                    .toolbar { Button("Cancel") { scanning = false } }
                }
            }
            #endif
            SecureField("Paste private dashboard link", text: $link)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            if let pairing = WebPairing(link) {
                Text("Share with \(pairing.origin)")
            } else if !link.isEmpty || scanError {
                Text("Scan unavailable or link invalid. Paste a fresh link from the configured dashboard.")
            }
        }
    }
}

#if os(iOS) && !targetEnvironment(macCatalyst)
private struct QRScanner: UIViewControllerRepresentable {
    let finish: (String?) -> Void

    @MainActor final class Coordinator: NSObject, DataScannerViewControllerDelegate {
        var finish: ((String?) -> Void)?
        func complete(_ value: String?) {
            let callback = finish
            finish = nil
            callback?(value)
        }

        func dataScanner(_ dataScanner: DataScannerViewController, didAdd addedItems: [RecognizedItem],
                         allItems: [RecognizedItem]) {
            for case .barcode(let barcode) in addedItems {
                dataScanner.stopScanning()
                complete(barcode.payloadStringValue)
                return
            }
        }

        func dataScanner(_ dataScanner: DataScannerViewController,
                         becameUnavailableWithError error: DataScannerViewController.ScanningUnavailable) {
            complete(nil)
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let scanner = DataScannerViewController(recognizedDataTypes: [.barcode(symbologies: [.qr])])
        let coordinator = context.coordinator
        coordinator.finish = finish
        scanner.delegate = coordinator
        Task { @MainActor in
            guard DataScannerViewController.isSupported,
                  await AVCaptureDevice.requestAccess(for: .video),
                  DataScannerViewController.isAvailable else {
                coordinator.complete(nil)
                return
            }
            guard coordinator.finish != nil else { return }
            do { try scanner.startScanning() }
            catch { coordinator.complete(nil) }
        }
        return scanner
    }

    func updateUIViewController(_ scanner: DataScannerViewController, context: Context) {}

    static func dismantleUIViewController(_ scanner: DataScannerViewController, coordinator: Coordinator) {
        coordinator.finish = nil
        scanner.stopScanning()
    }
}
#endif
