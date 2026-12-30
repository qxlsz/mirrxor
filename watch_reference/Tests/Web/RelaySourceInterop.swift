import Foundation
import HealthKit
import Network
import UniformTypeIdentifiers

private final class FakeMacTransport: RelayTransport {
    var onState: ((NWConnection.State) -> Void)?
    private var receiveCount = 0
    private var handshakeDone = false
    private(set) var frames: [Data] = []
    private(set) var forceCancelled = false

    func start() {
        Task { @MainActor [weak self] in
            self?.onState?(.ready)
        }
    }

    func send(_ data: Data, completion: @escaping (NWError?) -> Void) {
        if handshakeDone, data != Data("PING\n".utf8) {
            frames.append(data)
        }
        completion(nil)
    }

    func receive(length: Int, completion: @escaping (Data?, Bool, NWError?) -> Void) {
        receiveCount += 1
        if receiveCount == 1 && length == 3 {
            handshakeDone = true
            Task { @MainActor in
                completion(Data("OK\n".utf8), false, nil)
            }
        }
    }

    func cancel() {}
    func forceCancel() { forceCancelled = true }
}

private func makeCorpus(base: Date) -> ([HKQuantitySample], [HKQuantitySample]) {
    let watchEN = HKDevice(
        name: "Alex's Apple Watch",
        manufacturer: "Apple Inc.",
        model: "Watch",
        hardwareVersion: "Watch7,1"
    )
    let watchZH = HKDevice(
        name: "张伟的 Apple Watch",
        manufacturer: "Apple Inc.",
        model: "Watch",
        hardwareVersion: "Watch7,4"
    )
    let chestStrap = HKDevice(
        name: "Polar H10",
        manufacturer: "Polar Electro Oy",
        model: "H10",
        hardwareVersion: "3.0"
    )
    let armbandZH = HKDevice(
        name: "迈金心率臂带",
        manufacturer: "Magene",
        model: "H603",
        hardwareVersion: "1.2"
    )
    let earbuds = HKDevice(
        name: "Powerbeats Pro 2",
        manufacturer: "Apple Inc.",
        model: "Beats",
        hardwareVersion: "Beats2,1"
    )

    let eligible1 = HKQuantitySample(
        startDate: base,
        bpm: 72.5,
        sourceRevision: HKSourceRevision(
            source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
            productType: "Watch7,1"
        ),
        device: watchEN,
        metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.wrist.rawValue)]
    )
    let eligible2 = HKQuantitySample(
        startDate: base.addingTimeInterval(0.002),
        bpm: 78.0,
        sourceRevision: HKSourceRevision(
            source: HKSource(name: "张伟的 Apple Watch", bundleIdentifier: "com.apple.health.22222222-2222-2222-2222-222222222222"),
            productType: "Watch7,4"
        ),
        device: watchZH,
        metadata: nil
    )

    // 9 confirmed excluded samples (external BLE/earbuds, non-wrist sensor, manual NSNumber(2),
    // Apple non-sensor apps, third-party watchOS app, iPhone, invalid BPM).
    let excludedBatch1: [HKQuantitySample] = [
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.003),
            bpm: 131.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: chestStrap,
            metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.chest.rawValue)]
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.004),
            bpm: 122.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "张伟的 Apple Watch", bundleIdentifier: "com.apple.health.22222222-2222-2222-2222-222222222222"),
                productType: "Watch7,4"
            ),
            device: armbandZH,
            metadata: nil
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.005),
            bpm: 118.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: earbuds,
            metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.earLobe.rawValue)]
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.006),
            bpm: 88.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: watchEN,
            metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.finger.rawValue)]
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.007),
            bpm: 64.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: watchEN,
            metadata: [HKMetadataKeyWasUserEntered: NSNumber(value: 2)]
        ),
    ]

    let excludedBatch2: [HKQuantitySample] = [
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.008),
            bpm: 69.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "快捷指令", bundleIdentifier: "com.apple.shortcuts"),
                productType: "Watch7,4"
            ),
            device: nil,
            metadata: nil
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.009),
            bpm: 71.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Health", bundleIdentifier: "com.apple.Health"),
                productType: "Watch7,1"
            ),
            device: nil,
            metadata: nil
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.010),
            bpm: 84.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Apple Watch 心率助手", bundleIdentifier: "com.thirdparty.watchhr"),
                productType: "Watch7,1"
            ),
            device: watchEN,
            metadata: nil
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.011),
            bpm: 0.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: watchEN,
            metadata: nil
        ),
    ]

    // 4 unknown / ambiguous provenance samples
    let unknownBatch1: [HKQuantitySample] = [
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.012),
            bpm: 73.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: nil,
            metadata: nil
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.013),
            bpm: 74.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: nil
            ),
            device: watchEN,
            metadata: nil
        ),
    ]

    let unknownBatch2: [HKQuantitySample] = [
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.014),
            bpm: 75.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: watchEN,
            metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.other.rawValue)]
        ),
        HKQuantitySample(
            startDate: base.addingTimeInterval(0.015),
            bpm: 76.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Heart Rate", bundleIdentifier: "com.apple.HeartRate"),
                productType: "Watch7,1"
            ),
            device: watchEN,
            metadata: nil
        ),
    ]

    return ([eligible1] + excludedBatch1 + unknownBatch1, [eligible2] + excludedBatch2 + unknownBatch2)
}

private func reasonsDict(_ summary: ExclusionSummary) -> [String: Int] {
    var out: [String: Int] = [:]
    for entry in summary.entries {
        out[entry.reason.rawValue] = entry.count
    }
    return out
}

@main
struct RelaySourceInterop {
    @MainActor
    static func main() async {
        let args = CommandLine.arguments
        guard args.count >= 2 else {
            fputs("usage: RelaySourceInterop <webLink> [auditTmpDir]\n", stderr)
            exit(2)
        }
        let webLink = args[1]
        let auditTmp = args.count >= 3 ? args[2] : nil

        // 1. Path A: CSV PreviewSession + HealthReader.load + CoreTransferable export
        let csvEnd = Date()
        let csvBase = csvEnd.addingTimeInterval(-30)
        let (csvB1, csvB2) = makeCorpus(base: csvBase)
        SourceFixtureStore.shared.setSampleQuerySamples(csvB1 + csvB2)

        let previews = PreviewSession()
        previews.read(now: csvEnd)
        for _ in 0..<100 where previews.loading || previews.preview == nil {
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        guard let preview = previews.preview, let capturedCSVFile = previews.shareFile else {
            fputs("CSV preview did not load\n", stderr)
            exit(1)
        }
        let csvReasons = reasonsDict(preview.exclusions)
        let csvBpms = preview.rows.compactMap { row -> Double? in
            let parts = row.split(separator: ",")
            return parts.count == 2 ? Double(parts[1]) : nil
        }
        guard csvBpms == [72.5, 78.0] else {
            fputs("CSV BPM mismatch\n", stderr)
            exit(1)
        }
        if #available(iOS 18.2, macCatalyst 18.2, *) {
            do {
                let data = try await capturedCSVFile.exported(as: .commaSeparatedText)
                guard let expected = preview.csv, data == expected else {
                    fputs("CSV exported bytes mismatch\n", stderr)
                    exit(1)
                }
            } catch {
                fputs("Valid CSV export failed\n", stderr)
                exit(1)
            }
        }

        // 2. Path B: Default Mac Desk Relay (browser: false)
        let macTransport = FakeMacTransport()
        let macRelay = Relay(makeTransport: { _ in macTransport })
        let macLink = "watchref://192.168.42.17:54321/" + String(repeating: "a", count: 64) + "/" + String(repeating: "b", count: 32)
        macRelay.start(macLink, workout: false) // default browser = false
        for _ in 0..<100 where !SourceFixtureStore.shared.hasOpenStream() {
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        try? await Task.sleep(nanoseconds: 25_000_000)
        let macBase = Date().addingTimeInterval(-0.020)
        let (macB1, macB2) = makeCorpus(base: macBase)
        _ = SourceFixtureStore.shared.deliverStreamBatch(macB1 + macB2)
        for _ in 0..<100 where macRelay.sent < 2 || macRelay.exclusions.total < 13 {
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        let macReasons = reasonsDict(macRelay.exclusions)
        struct WireSample: Decodable { let bpm: Double }
        let macBpms = macTransport.frames.compactMap {
            try? JSONDecoder().decode(WireSample.self, from: $0).bpm
        }
        guard macBpms == [72.5, 78.0] else {
            fputs("Mac Desk BPM mismatch\n", stderr)
            exit(1)
        }
        let macSent = macRelay.sent
        let macSkipped = macRelay.skipped
        let macExcluded = macRelay.exclusions.excluded
        let macUnknown = macRelay.exclusions.unknown
        macRelay.stop()
        guard macTransport.forceCancelled, !macRelay.active else {
            fputs("Mac Desk stop did not forceCancel\n", stderr)
            exit(1)
        }

        // 3. Path C: Opt-in HTTPS WebRelay (browser: true) + CSV cancellation & revocation + stop teardown
        let webRelay = Relay()
        webRelay.start(webLink, workout: false, browser: true)
        if webRelay.active { previews.setRelayActive(true) }

        let csvCleared = (previews.preview == nil && previews.shareFile == nil)
        var csvRevoked = false
        if #available(iOS 18.2, macCatalyst 18.2, *) {
            do {
                _ = try await capturedCSVFile.exported(as: .commaSeparatedText)
                csvRevoked = false
            } catch {
                csvRevoked = true
            }
        } else {
            csvRevoked = (previews.shareFile == nil)
        }

        // Wait for WebRelay POST /api/join + HKAnchoredObjectQueryDescriptor stream open
        for _ in 0..<200 where webRelay.status != "Connected · waiting for Watch samples" {
            if !webRelay.active {
                fputs("WebRelay failed to connect\n", stderr)
                exit(1)
            }
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        try? await Task.sleep(nanoseconds: 30_000_000)

        // Deliver Batch 1 (eligible #1 + 5 excluded + 2 unknown)
        let webBase1 = Date().addingTimeInterval(-0.020)
        let (webB1, _) = makeCorpus(base: webBase1)
        _ = SourceFixtureStore.shared.deliverStreamBatch(webB1)
        for _ in 0..<100 where webRelay.sent < 1 || webRelay.exclusions.total < 7 {
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        // Clear 210 ms WebRelay send pacing and let seq 1 ack finish
        try? await Task.sleep(nanoseconds: 320_000_000)

        // Deliver Batch 2 (eligible #2 + 4 excluded + 2 unknown)
        let webBase2 = Date().addingTimeInterval(-0.020)
        let (_, webB2) = makeCorpus(base: webBase2)
        _ = SourceFixtureStore.shared.deliverStreamBatch(webB2)
        for _ in 0..<100 where webRelay.sent < 2 || webRelay.exclusions.total < 13 {
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        // Allow seq 2 HTTP POST /api/send acknowledgement before teardown
        try? await Task.sleep(nanoseconds: 180_000_000)

        let webSent = webRelay.sent
        let webSkipped = webRelay.skipped
        let webExcluded = webRelay.exclusions.excluded
        let webUnknown = webRelay.exclusions.unknown
        let webReasons = reasonsDict(webRelay.exclusions)

        // Background stop + post-stop sample drop check
        webRelay.stop("Stopped in background.")
        let postStopSample = HKQuantitySample(
            startDate: Date().addingTimeInterval(-0.005),
            bpm: 99.0,
            sourceRevision: HKSourceRevision(
                source: HKSource(name: "Alex's Apple Watch", bundleIdentifier: "com.apple.health.11111111-1111-1111-1111-111111111111"),
                productType: "Watch7,1"
            ),
            device: HKDevice(
                name: "Alex's Apple Watch",
                manufacturer: "Apple Inc.",
                model: "Watch",
                hardwareVersion: "Watch7,1"
            ),
            metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.wrist.rawValue)]
        )
        _ = SourceFixtureStore.shared.deliverStreamBatch([postStopSample])
        try? await Task.sleep(nanoseconds: 250_000_000)

        let tempFileCount: Int
        if let auditTmp {
            let items = (try? FileManager.default.contentsOfDirectory(atPath: auditTmp)) ?? []
            tempFileCount = items.count
        } else {
            tempFileCount = 0
        }

        let parity = (preview.exclusions.excluded == macExcluded &&
                      macExcluded == webExcluded &&
                      preview.exclusions.unknown == macUnknown &&
                      macUnknown == webUnknown &&
                      csvReasons == macReasons &&
                      macReasons == webReasons)

        let summary: [String: Any] = [
            "csv_row_count": preview.rows.count,
            "csv_excluded": preview.exclusions.excluded,
            "csv_unknown": preview.exclusions.unknown,
            "csv_reasons": csvReasons,
            "mac_sent": macSent,
            "mac_skipped": macSkipped,
            "mac_frame_count": macTransport.frames.count,
            "mac_excluded": macExcluded,
            "mac_unknown": macUnknown,
            "mac_reasons": macReasons,
            "web_sent": webSent,
            "web_skipped": webSkipped,
            "web_excluded": webExcluded,
            "web_unknown": webUnknown,
            "web_reasons": webReasons,
            "web_sent_after_stop": webRelay.sent,
            "web_active_after_stop": webRelay.active,
            "csv_cleared_on_web_relay_start": csvCleared,
            "csv_handle_revoked_on_web_relay_start": csvRevoked,
            "csv_temp_files": tempFileCount,
            "parity_csv_mac_web_exclusions": parity,
            "mac_and_csv_bpms_match": (csvBpms == [72.5, 78.0] && macBpms == [72.5, 78.0]),
        ]
        let out = try! JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys])
        print(String(decoding: out, as: UTF8.self))
        exit(parity && csvCleared && csvRevoked && !webRelay.active && webRelay.sent == 2 && tempFileCount == 0 ? 0 : 1)
    }
}
