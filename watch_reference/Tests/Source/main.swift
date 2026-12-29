import Foundation
import HealthKit

// Isolated synthetic source-provenance evaluator and Desk-mode relay driver.
// Compiles alongside unmodified Reference.swift, HealthReader.swift, Relay.swift,
// WorkoutWire.swift, PhoneBridge.swift and a loopback-enabled copy of Pairing.swift.
// Never touches real HealthKit data or modifies production code.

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
    // user_entered_encoding: nil, "bool_true", "bool_false", "nsnumber_true",
    // "nsnumber_1", "nsnumber_0", "nsnumber_2", "swift_int_1", "swift_int_0"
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

// MARK: - Isolated comparator classifiers (for audit comparison only; production code is unchanged)

enum ProvenanceVerdict: String {
    case accept
    case ambiguous
    case reject
}

struct ClassifierResult {
    let verdict: ProvenanceVerdict
    let reason: String
}

enum SourceClassifiers {
    static let watchProductRegex = #"^Watch[0-9]+,[0-9]+$"#
    static let watchProductCaseInsensitiveRegex = #"^[Ww]atch[0-9]+,[0-9]+$"#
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

    // Classifier 1: Current unmodified production HealthReader.reading + Reference.Reading
    static func current(_ sample: HKQuantitySample) -> ClassifierResult {
        let reading = HealthReader.reading(sample)
        if !reading.valid {
            return ClassifierResult(verdict: .reject, reason: reading.manual ? "manual" : "invalid_bpm")
        }
        if !reading.isWatch {
            return ClassifierResult(verdict: .reject, reason: "unverified_source")
        }
        return ClassifierResult(verdict: .accept, reason: "current_watch")
    }

    // Classifier 2: Closest alternative — Apple HKQuery device-property model (HKDevice only)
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

    // Classifier 3: Conservative-Veto (binary hardening of Current: vetoes documented contradictions,
    // still accepts device==nil on com.apple.* + Watch<m>,<n> with explicit caveat)
    static func conservativeVeto(_ sample: HKQuantitySample) -> ClassifierResult {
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

    // Classifier 4: Conservative-Strict (explicit tri-state: accept / ambiguous / reject;
    // refuses to fabricate provenance when metadata is missing, partial, or unverified)
    static func conservativeStrict(_ sample: HKQuantitySample) -> ClassifierResult {
        if !validBPM(sample) { return ClassifierResult(verdict: .reject, reason: "invalid_bpm") }
        if isUserEnteredNSNumber(sample) { return ClassifierResult(verdict: .reject, reason: "manual") }

        let bundle = sample.sourceRevision.source.bundleIdentifier
        let product = sample.sourceRevision.productType

        // 1. Missing source info entirely -> ambiguous (not confirmed non-Watch)
        if bundle.isEmpty {
            return ClassifierResult(verdict: .ambiguous, reason: "missing_source_info")
        }
        // 2. Confirmed non-Apple third-party app bundle -> reject
        if !bundle.hasPrefix("com.apple.") {
            return ClassifierResult(verdict: .reject, reason: "non_apple_bundle")
        }
        // 3. Known Apple manual / automation bundle -> reject
        if isNonSensorAppleBundle(bundle) {
            return ClassifierResult(verdict: .reject, reason: "apple_non_sensor_bundle")
        }

        // 4. Explicit sensor location contradiction -> reject; .other -> ambiguous
        if let loc = sensorLocation(sample) {
            if loc != .wrist && loc != .other {
                return ClassifierResult(verdict: .reject, reason: "non_wrist_sensor_location")
            }
        }

        // 5. Explicit device contradiction -> reject (even if productType is nil)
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
        }

        // 6. Inspect sourceRevision.productType
        guard let product, !product.isEmpty else {
            if sample.device != nil {
                return ClassifierResult(verdict: .ambiguous, reason: "missing_product_type_with_watch_device")
            }
            return ClassifierResult(verdict: .ambiguous, reason: "missing_product_type")
        }
        if !matchesASCIIWatchModel(product) {
            // Known Apple non-Watch hardware families -> reject
            if product.hasPrefix("iPhone") || product.hasPrefix("iPad") || product.hasPrefix("Mac")
                || product.hasPrefix("RealityDevice") || product.hasPrefix("AppleTV")
            {
                return ClassifierResult(verdict: .reject, reason: "non_watch_apple_product_type")
            }
            // Lowercase "watch2,4" (printed in Apple web doc prose) -> ambiguous
            if product.range(of: watchProductCaseInsensitiveRegex, options: .regularExpression) != nil {
                return ClassifierResult(verdict: .ambiguous, reason: "lowercase_product_type")
            }
            // Malformed / non-ASCII digits -> ambiguous
            return ClassifierResult(verdict: .ambiguous, reason: "malformed_product_type")
        }

        // 7. Require corroborating HKDevice (refuse to fabricate provenance when device is missing/partial)
        guard let device = sample.device else {
            return ClassifierResult(verdict: .ambiguous, reason: "missing_device")
        }
        guard device.manufacturer == "Apple Inc.",
              device.model == "Watch",
              let hw = device.hardwareVersion,
              matchesASCIIWatchModel(hw)
        else {
            return ClassifierResult(verdict: .ambiguous, reason: "incomplete_device")
        }

        // 8. Hardware version mismatch between sourceRevision and HKDevice -> ambiguous
        if hw != product {
            return ClassifierResult(verdict: .ambiguous, reason: "watch_hardware_mismatch")
        }

        // 9. Explicit .other sensor location -> ambiguous
        if sensorLocation(sample) == .other {
            return ClassifierResult(verdict: .ambiguous, reason: "sensor_location_other")
        }

        // 10. Non-com.apple.health.* Apple bundle on Watch (undocumented whether first-party
        // Watch apps write under com.apple.health.<UUID> or their app bundle) -> ambiguous
        if !bundle.hasPrefix("com.apple.health.") {
            return ClassifierResult(verdict: .ambiguous, reason: "unverified_apple_bundle")
        }

        return ClassifierResult(verdict: .accept, reason: "verified_watch")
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

        // Exercise unmodified CSV path (HealthReader.load) on this single fixture
        SourceFixtureStore.shared.setSampleQuerySamples([sample])
        let singlePreview = try! await HealthReader.load(interval)
        let reading = HealthReader.reading(sample)

        let cur = SourceClassifiers.current(sample)
        let alt = SourceClassifiers.closestAlternativeHKDevice(sample)
        let veto = SourceClassifiers.conservativeVeto(sample)
        let strict = SourceClassifiers.conservativeStrict(sample)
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
            "csv_unverified": singlePreview.unverified,
            "desk_frame_accepted": reading.frame != nil,
            "desk_frame": deskFrame,
            "current": ["verdict": cur.verdict.rawValue, "reason": cur.reason],
            "closest_alternative": ["verdict": alt.verdict.rawValue, "reason": alt.reason],
            "conservative_veto": ["verdict": veto.verdict.rawValue, "reason": veto.reason],
            "conservative_strict": ["verdict": strict.verdict.rawValue, "reason": strict.reason],
            "naive_localized_name": ["verdict": naive.verdict.rawValue, "reason": naive.reason],
        ]
        perFixture.append(entry)
    }

    // Exercise unmodified CSV path on the full mixed 42-fixture batch
    SourceFixtureStore.shared.setSampleQuerySamples(allSamples)
    let batchPreview = try! await HealthReader.load(interval)
    let csvText = batchPreview.csv.map { String(decoding: $0, as: UTF8.self) } ?? ""

    let payload: [String: Any] = [
        "locale": Locale.current.identifier,
        "calendar": String(describing: Calendar.current.identifier),
        "batch_csv_rows": batchPreview.rows.count,
        "batch_csv_excluded": batchPreview.excluded,
        "batch_csv_unverified": batchPreview.unverified,
        "batch_csv_text": csvText,
        "fixtures": perFixture,
    ]
    let out = try! JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys])
    print(String(decoding: out, as: UTF8.self))
    fflush(stdout)
    exit(0)
}

@MainActor
func runDeskRelay(fixturesPath: String, link: String) async {
    let data = try! Data(contentsOf: URL(fileURLWithPath: fixturesPath))
    let specs = try! JSONDecoder().decode([FixtureSpec].self, from: data)

    let relay = Relay()
    relay.start(link, workout: false)

    let connectLimit = Date().addingTimeInterval(10.0)
    while relay.active && Date() < connectLimit {
        if relay.status.hasPrefix("Connected") && SourceFixtureStore.shared.hasOpenStream() {
            break
        }
        try? await Task.sleep(for: .milliseconds(10))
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

    // Wait briefly so all 42 fixtures fit cleanly in [sessionStart, now] with distinct ms timestamps.
    try? await Task.sleep(for: .milliseconds(120))
    let base = sessionStart.addingTimeInterval(0.010)
    var samples: [HKQuantitySample] = []
    var stampToId: [String: String] = [:]
    for (idx, spec) in specs.enumerated() {
        let shifted = FixtureSpec(
            id: spec.id,
            group: spec.group,
            ground_truth: spec.ground_truth,
            basis: spec.basis,
            offset_ms: idx * 2, // 0..82 ms after base, well inside [sessionStart, now]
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

    _ = SourceFixtureStore.shared.deliverStreamBatch(samples)
    // Wait until Relay has processed every sample in the batch (sent + skipped == specs.count)
    let processLimit = Date().addingTimeInterval(5.0)
    while relay.active && (relay.sent + relay.skipped) < specs.count && Date() < processLimit {
        try? await Task.sleep(for: .milliseconds(10))
    }
    // Give NWConnection a brief moment to flush TLS records over loopback before stopping
    try? await Task.sleep(for: .milliseconds(250))

    let sent = relay.sent
    let skipped = relay.skipped
    let status = relay.status
    relay.stop("Audit complete")

    let payload: [String: Any] = [
        "locale": Locale.current.identifier,
        "calendar": String(describing: Calendar.current.identifier),
        "sent": sent,
        "skipped": skipped,
        "status": status,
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
        await runDeskRelay(fixturesPath: fixturesPath, link: link)
    default:
        fatalError("Unknown mode: \(mode)")
    }
}
dispatchMain()
