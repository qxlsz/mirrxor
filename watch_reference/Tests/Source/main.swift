import Foundation
import HealthKit

// Isolated synthetic source-provenance evaluator and Desk-mode relay driver.
// Compiles alongside unmodified production Reference.swift, HealthReader.swift, Relay.swift,
// WorkoutWire.swift, PhoneBridge.swift and a loopback-enabled copy of Pairing.swift.
// Never touches real HealthKit data or external hosts.

struct DeviceSpec: Decodable {
    let name: String?
    let manufacturer: String?
    let model: String?
    let hardware_version: String?
    let firmware_version: String?
    let software_version: String?
    let local_identifier: String?
    let udi_device_identifier: String?
}

struct FixtureSpec: Decodable {
    let id: String
    let group: String
    let ground_truth: String
    let basis: String
    let offset_ms: Int
    let bpm: String
    let source_name: String
    let bundle_id: String
    let product_type: String?
    let source_version: String?
    let os_major: Int?
    let device: DeviceSpec?
    let user_entered_encoding: String?
    let sensor_location: Int?
    let motion_context: Int?
}

func parseBPM(_ raw: String) -> Double {
    switch raw.lowercased() {
    case "nan": return .nan
    case "inf", "+inf", "infinity": return .infinity
    case "-inf", "-infinity": return -.infinity
    default: return Double(raw)!
    }
}

func makeSample(_ spec: FixtureSpec, base: Date) -> HKQuantitySample {
    let date = base.addingTimeInterval(Double(spec.offset_ms) / 1000.0)
    let source = HKSource(name: spec.source_name, bundleIdentifier: spec.bundle_id)
    let osVer = OperatingSystemVersion(
        majorVersion: spec.os_major ?? 11,
        minorVersion: 0,
        patchVersion: 0
    )
    let revision = HKSourceRevision(
        source: source,
        version: spec.source_version,
        productType: spec.product_type,
        operatingSystemVersion: osVer
    )
    let device: HKDevice? = spec.device.map { d in
        HKDevice(
            name: d.name,
            manufacturer: d.manufacturer,
            model: d.model,
            hardwareVersion: d.hardware_version,
            firmwareVersion: d.firmware_version,
            softwareVersion: d.software_version,
            localIdentifier: d.local_identifier,
            udiDeviceIdentifier: d.udi_device_identifier
        )
    }
    var metadata: [String: Any] = [:]
    if let enc = spec.user_entered_encoding {
        switch enc {
        case "bool_true": metadata[HKMetadataKeyWasUserEntered] = true
        case "bool_false": metadata[HKMetadataKeyWasUserEntered] = false
        case "nsnumber_true": metadata[HKMetadataKeyWasUserEntered] = NSNumber(value: true)
        case "nsnumber_1": metadata[HKMetadataKeyWasUserEntered] = NSNumber(value: 1)
        case "nsnumber_0": metadata[HKMetadataKeyWasUserEntered] = NSNumber(value: 0)
        case "nsnumber_2": metadata[HKMetadataKeyWasUserEntered] = NSNumber(value: 2)
        case "swift_int_1": metadata[HKMetadataKeyWasUserEntered] = 1
        case "swift_int_0": metadata[HKMetadataKeyWasUserEntered] = 0
        default: fatalError("Unknown user_entered_encoding: \(enc)")
        }
    }
    if let loc = spec.sensor_location {
        metadata[HKMetadataKeyHeartRateSensorLocation] = NSNumber(value: loc)
    }
    if let ctx = spec.motion_context {
        metadata[HKMetadataKeyHeartRateMotionContext] = NSNumber(value: ctx)
    }
    return HKQuantitySample(
        startDate: date,
        endDate: date,
        bpm: parseBPM(spec.bpm),
        sourceRevision: revision,
        device: device,
        metadata: metadata.isEmpty ? nil : metadata
    )
}

// MARK: - Production three-way check + isolated comparator classifiers

enum AuditVerdict: String {
    case accept
    case ambiguous
    case reject
}

struct ClassifierResult {
    let verdict: AuditVerdict
    let reason: String
}

enum SourceClassifiers {
    static let watchProductRegex = #"^Watch[0-9]+,[0-9]+$"#
    static let knownNonSensorAppleBundles: Set<String> = [
        "com.apple.Health",
        "com.apple.shortcuts",
    ]

    static func matchesASCIIWatchModel(_ value: String?) -> Bool {
        guard let value else { return false }
        return value.range(of: watchProductRegex, options: .regularExpression) != nil
    }

    static func isUserEnteredNSNumber(_ sample: HKQuantitySample) -> Bool {
        guard let raw = sample.metadata?[HKMetadataKeyWasUserEntered] else { return false }
        if let num = raw as? NSNumber { return num.boolValue }
        if let flag = raw as? Bool { return flag }
        return false
    }

    static func validBPM(_ sample: HKQuantitySample) -> Bool {
        let bpm = sample.quantity.doubleValue(for: HKUnit.count().unitDivided(by: .minute()))
        return bpm.isFinite && bpm > 0 && bpm <= 300
    }

    static func sensorLocation(_ sample: HKQuantitySample) -> HKHeartRateSensorLocation? {
        guard let raw = (sample.metadata?[HKMetadataKeyHeartRateSensorLocation] as? NSNumber)?.intValue
        else { return nil }
        return HKHeartRateSensorLocation(rawValue: raw)
    }

    static func isNonSensorAppleBundle(_ bundle: String) -> Bool {
        knownNonSensorAppleBundles.contains(bundle) || bundle.hasPrefix("com.apple.shortcuts.")
    }

    // Production three-way conservative filter (actual HealthReader.reading + Reading.verdict)
    static func productionThreeWay(_ sample: HKQuantitySample) -> ClassifierResult {
        let reading = HealthReader.reading(sample)
        switch reading.verdict {
        case .eligible:
            return ClassifierResult(verdict: .accept, reason: "eligible")
        case .unknown(let reason):
            return ClassifierResult(verdict: .ambiguous, reason: reason.rawValue)
        case .excluded(let reason):
            return ClassifierResult(verdict: .reject, reason: reason.rawValue)
        }
    }

    // Historical pre-hardening filter (commit 1b9a41d baseline for regression comparison)
    static func legacyV1(_ sample: HKQuantitySample) -> ClassifierResult {
        let bpm = sample.quantity.doubleValue(for: HKUnit.count().unitDivided(by: .minute()))
        let manual = sample.metadata?[HKMetadataKeyWasUserEntered] as? Bool == true
        if manual || !bpm.isFinite || bpm <= 0 || bpm > 300 {
            return ClassifierResult(verdict: .reject, reason: manual ? "manual" : "invalid_bpm")
        }
        let bundle = sample.sourceRevision.source.bundleIdentifier
        if bundle.hasPrefix("com.apple.") && matchesASCIIWatchModel(sample.sourceRevision.productType) {
            return ClassifierResult(verdict: .accept, reason: "legacy_watch")
        }
        return ClassifierResult(verdict: .reject, reason: "unverified_source")
    }

    // Closest alternative: Apple HKQuery device-property model (HKDevice only)
    static func closestAlternativeHKDevice(_ sample: HKQuantitySample) -> ClassifierResult {
        if !validBPM(sample) { return ClassifierResult(verdict: .reject, reason: "invalid_bpm") }
        if isUserEnteredNSNumber(sample) { return ClassifierResult(verdict: .reject, reason: "manual") }
        guard let device = sample.device else {
            return ClassifierResult(verdict: .reject, reason: "missing_device")
        }
        guard device.manufacturer == "Apple Inc.", device.model == "Watch" else {
            return ClassifierResult(verdict: .reject, reason: "non_watch_device")
        }
        return ClassifierResult(verdict: .accept, reason: "hkdevice_watch")
    }

    // Veto-only comparator: binary hardening that rejects documented contradictions
    // but accepts missing/partial device and alternate com.apple.* bundles on Watch
    static func vetoOnly(_ sample: HKQuantitySample) -> ClassifierResult {
        if !validBPM(sample) { return ClassifierResult(verdict: .reject, reason: "invalid_bpm") }
        if isUserEnteredNSNumber(sample) { return ClassifierResult(verdict: .reject, reason: "manual") }
        let bundle = sample.sourceRevision.source.bundleIdentifier
        if !bundle.hasPrefix("com.apple.") {
            return ClassifierResult(verdict: .reject, reason: "non_apple_bundle")
        }
        if isNonSensorAppleBundle(bundle) {
            return ClassifierResult(verdict: .reject, reason: "apple_non_sensor_bundle")
        }
        guard matchesASCIIWatchModel(sample.sourceRevision.productType) else {
            return ClassifierResult(verdict: .reject, reason: "non_watch_or_missing_product_type")
        }
        if let loc = sensorLocation(sample), loc != .wrist && loc != .other {
            return ClassifierResult(verdict: .reject, reason: "non_wrist_sensor_location")
        }
        if let device = sample.device {
            if let mfg = device.manufacturer, mfg != "Apple Inc." {
                return ClassifierResult(verdict: .reject, reason: "non_apple_device_manufacturer")
            }
            if let model = device.model, model != "Watch" {
                return ClassifierResult(verdict: .reject, reason: "non_watch_device_model")
            }
            if let hw = device.hardwareVersion, !matchesASCIIWatchModel(hw) {
                return ClassifierResult(verdict: .reject, reason: "non_watch_device_hardware")
            }
            return ClassifierResult(verdict: .accept, reason: "watch_device_consistent")
        }
        return ClassifierResult(verdict: .accept, reason: "watch_source_missing_device_caveat")
    }

    // Control classifier: Naive localized display-name heuristic (demonstrates locale failure)
    static func naiveLocalizedName(_ sample: HKQuantitySample) -> ClassifierResult {
        if !validBPM(sample) { return ClassifierResult(verdict: .reject, reason: "invalid_bpm") }
        if isUserEnteredNSNumber(sample) { return ClassifierResult(verdict: .reject, reason: "manual") }
        let name = sample.sourceRevision.source.name
        if name == "Health" { return ClassifierResult(verdict: .reject, reason: "english_health_name") }
        if name.contains("Apple Watch") {
            return ClassifierResult(verdict: .accept, reason: "name_contains_apple_watch")
        }
        return ClassifierResult(verdict: .reject, reason: "name_missing_apple_watch")
    }
}

func argValue(_ flag: String) -> String? {
    guard let idx = CommandLine.arguments.firstIndex(of: flag), idx + 1 < CommandLine.arguments.count
    else { return nil }
    return CommandLine.arguments[idx + 1]
}

func serializeExclusions(_ summary: ExclusionSummary) -> [String: Any] {
    var counts: [String: Int] = [:]
    for entry in summary.entries {
        counts[entry.reason.rawValue] = entry.count
    }
    return [
        "excluded": summary.excluded,
        "unknown": summary.unknown,
        "total": summary.total,
        "counts": counts,
        "lines": summary.lines,
    ]
}

@MainActor
func runEvaluate(fixturesPath: String) async {
    let data = try! Data(contentsOf: URL(fileURLWithPath: fixturesPath))
    let specs = try! JSONDecoder().decode([FixtureSpec].self, from: data)
    let base = ISO8601DateFormatter().date(from: "2026-01-02T03:04:00Z")!
    let interval = DateInterval(start: base, duration: 120)

    var allSamples: [HKQuantitySample] = []
    var perFixture: [[String: Any]] = []

    for spec in specs {
        let sample = makeSample(spec, base: base)
        allSamples.append(sample)

        // Exercise actual production CSV path (HealthReader.load -> Preview)
        SourceFixtureStore.shared.setSampleQuerySamples([sample])
        let singlePreview = try! await HealthReader.load(interval)
        let reading = HealthReader.reading(sample)

        let prod = SourceClassifiers.productionThreeWay(sample)
        let legacy = SourceClassifiers.legacyV1(sample)
        let alt = SourceClassifiers.closestAlternativeHKDevice(sample)
        let veto = SourceClassifiers.vetoOnly(sample)
        let naive = SourceClassifiers.naiveLocalizedName(sample)

        let csvRow: Any = singlePreview.rows.first ?? NSNull()
        let deskFrame: Any = reading.frame.map { String(decoding: $0, as: UTF8.self) } ?? NSNull()
        let entry: [String: Any] = [
            "id": spec.id,
            "group": spec.group,
            "ground_truth": spec.ground_truth,
            "basis": spec.basis,
            "timestamp_utc": reading.timestamp,
            "csv_accepted": !singlePreview.rows.isEmpty,
            "csv_row": csvRow,
            "csv_excluded": singlePreview.excluded,
            "csv_unknown": singlePreview.unknown,
            "desk_frame_accepted": reading.frame != nil,
            "desk_frame": deskFrame,
            "production": ["verdict": prod.verdict.rawValue, "reason": prod.reason],
            "legacy_v1": ["verdict": legacy.verdict.rawValue, "reason": legacy.reason],
            "closest_alternative": ["verdict": alt.verdict.rawValue, "reason": alt.reason],
            "veto_only": ["verdict": veto.verdict.rawValue, "reason": veto.reason],
            "naive_localized_name": ["verdict": naive.verdict.rawValue, "reason": naive.reason],
        ]
        perFixture.append(entry)
    }

    // Exercise production CSV path on the full mixed batch
    SourceFixtureStore.shared.setSampleQuerySamples(allSamples)
    let batchPreview = try! await HealthReader.load(interval)
    let csvText = batchPreview.csv.map { String(decoding: $0, as: UTF8.self) } ?? ""

    let payload: [String: Any] = [
        "locale": Locale.current.identifier,
        "calendar": String(describing: Calendar.current.identifier),
        "batch_csv_rows": batchPreview.rows.count,
        "batch_csv_excluded": batchPreview.excluded,
        "batch_csv_unknown": batchPreview.unknown,
        "batch_csv_longest_gap": batchPreview.longestGap,
        "batch_csv_exclusions": serializeExclusions(batchPreview.exclusions),
        "batch_csv_text": csvText,
        "fixtures": perFixture,
    ]
    let out = try! JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys])
    print(String(decoding: out, as: UTF8.self))
    fflush(stdout)
    exit(0)
}

@MainActor
func runDeskRelay(fixturesPath: String, link: String, wrongPin: Bool) async {
    let data = try! Data(contentsOf: URL(fileURLWithPath: fixturesPath))
    let specs = try! JSONDecoder().decode([FixtureSpec].self, from: data)

    let effectiveLink: String
    if wrongPin {
        let parts = link.split(separator: "/")
        // watchref://host:port/<pin>/<token>
        effectiveLink = "\(parts[0])//\(parts[1])/\(String(repeating: "0", count: 64))/\(parts[3])"
    } else {
        effectiveLink = link
    }

    let relay = Relay()
    relay.start(effectiveLink, workout: false)

    let connectLimit = Date().addingTimeInterval(wrongPin ? 4.0 : 10.0)
    while relay.active && Date() < connectLimit {
        if relay.status.hasPrefix("Connected") && SourceFixtureStore.shared.hasOpenStream() {
            break
        }
        try? await Task.sleep(for: .milliseconds(10))
    }

    if wrongPin {
        let payload: [String: Any] = [
            "active": relay.active,
            "status": relay.status,
            "sent": relay.sent,
            "skipped": relay.skipped,
            "stream_opened": SourceFixtureStore.shared.hasOpenStream(),
        ]
        relay.stop("Done")
        print(String(decoding: try! JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]), as: UTF8.self))
        fflush(stdout)
        exit(0)
    }

    guard relay.active, let sessionStart = SourceFixtureStore.shared.streamStartDate() else {
        let fail: [String: Any] = [
            "error": "relay_failed_to_connect",
            "status": relay.status,
            "active": relay.active,
        ]
        print(String(decoding: try! JSONSerialization.data(withJSONObject: fail), as: UTF8.self))
        exit(1)
    }

    try? await Task.sleep(for: .milliseconds(140))
    let base = sessionStart.addingTimeInterval(0.010)
    var samples: [HKQuantitySample] = []
    var stampToId: [String: String] = [:]
    for (idx, spec) in specs.enumerated() {
        let shifted = FixtureSpec(
            id: spec.id,
            group: spec.group,
            ground_truth: spec.ground_truth,
            basis: spec.basis,
            offset_ms: idx * 2,
            bpm: spec.bpm,
            source_name: spec.source_name,
            bundle_id: spec.bundle_id,
            product_type: spec.product_type,
            source_version: spec.source_version,
            os_major: spec.os_major,
            device: spec.device,
            user_entered_encoding: spec.user_entered_encoding,
            sensor_location: spec.sensor_location,
            motion_context: spec.motion_context
        )
        let sample = makeSample(shifted, base: base)
        samples.append(sample)
        stampToId[utcTimestamp(sample.startDate)] = spec.id
    }

    // Also include one pre-start valid Watch sample to confirm out-of-window samples
    // increment skipped without polluting source exclusion reason counts.
    let preStartWatch = HKQuantitySample(
        startDate: sessionStart.addingTimeInterval(-5.0),
        endDate: sessionStart.addingTimeInterval(-5.0),
        bpm: 71.0,
        sourceRevision: HKSourceRevision(
            source: HKSource(name: "Apple Watch", bundleIdentifier: "com.apple.health.prestart"),
            version: "11.0",
            productType: "Watch7,1"
        ),
        device: HKDevice(name: "Apple Watch", manufacturer: "Apple Inc.", model: "Watch", hardwareVersion: "Watch7,1"),
        metadata: nil
    )
    let allDelivered = [preStartWatch] + samples

    _ = SourceFixtureStore.shared.deliverStreamBatch(allDelivered)
    let processLimit = Date().addingTimeInterval(5.0)
    while relay.active && (relay.sent + relay.skipped) < allDelivered.count && Date() < processLimit {
        try? await Task.sleep(for: .milliseconds(10))
    }
    try? await Task.sleep(for: .milliseconds(250))

    let sent = relay.sent
    let skipped = relay.skipped
    let status = relay.status
    let exclusions = serializeExclusions(relay.exclusions)
    relay.stop("Audit complete")
    // Verify post-stop delivery is ignored and cannot alter sent or exclusions
    _ = SourceFixtureStore.shared.deliverStreamBatch(samples)
    try? await Task.sleep(for: .milliseconds(80))

    let payload: [String: Any] = [
        "locale": Locale.current.identifier,
        "calendar": String(describing: Calendar.current.identifier),
        "sent": sent,
        "skipped": skipped,
        "post_stop_sent": relay.sent,
        "post_stop_active": relay.active,
        "status": status,
        "exclusions": exclusions,
        "stamp_to_id": stampToId,
    ]
    let out = try! JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys])
    print(String(decoding: out, as: UTF8.self))
    fflush(stdout)
    exit(0)
}

let mode = argValue("--mode") ?? "evaluate"
let fixturesPath = argValue("--fixtures")!

Task { @MainActor in
    switch mode {
    case "evaluate":
        await runEvaluate(fixturesPath: fixturesPath)
    case "desk-relay":
        let link = argValue("--link")!
        let wrongPin = CommandLine.arguments.contains("--wrong-pin")
        await runDeskRelay(fixturesPath: fixturesPath, link: link, wrongPin: wrongPin)
    default:
        fatalError("Unknown mode: \(mode)")
    }
}
dispatchMain()
