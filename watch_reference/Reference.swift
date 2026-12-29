import Foundation

enum ExclusionReason: String, CaseIterable, Equatable, Hashable {
    case invalidBPM
    case manualEntry
    case nonWatchSource
    case otherDeviceOrSensor
    case missingSourceOrProduct
    case missingOrPartialDevice
    case unverifiedAppleSource
    case uncertainMetadata

    var isUnknown: Bool {
        switch self {
        case .missingSourceOrProduct, .missingOrPartialDevice,
             .unverifiedAppleSource, .uncertainMetadata:
            return true
        case .invalidBPM, .manualEntry, .nonWatchSource, .otherDeviceOrSensor:
            return false
        }
    }

    // Aggregate non-identifying labels only. Never expose bundle IDs, device names,
    // model codes, timestamps, or claims of sensor certainty.
    var label: String {
        switch self {
        case .invalidBPM: return "Invalid BPM"
        case .manualEntry: return "Manual entry"
        case .nonWatchSource: return "Non-Watch app or source"
        case .otherDeviceOrSensor: return "Other device or non-wrist sensor"
        case .missingSourceOrProduct: return "Missing source or product metadata"
        case .missingOrPartialDevice: return "Missing or partial device metadata"
        case .unverifiedAppleSource: return "Unverified Apple source bundle"
        case .uncertainMetadata: return "Uncertain hardware or sensor metadata"
        }
    }
}

enum SourceVerdict: Equatable {
    case eligible
    case unknown(ExclusionReason)
    case excluded(ExclusionReason)
}

struct ExclusionSummary: Equatable {
    struct Entry: Equatable, Identifiable {
        let reason: ExclusionReason
        let count: Int
        var id: ExclusionReason { reason }
    }

    private(set) var excluded = 0
    private(set) var unknown = 0
    private(set) var counts: [ExclusionReason: Int] = [:]

    var total: Int { excluded + unknown }

    var entries: [Entry] {
        ExclusionReason.allCases.compactMap { reason in
            guard let count = counts[reason], count > 0 else { return nil }
            return Entry(reason: reason, count: count)
        }
    }

    var lines: [String] {
        entries.map { "\($0.reason.label): \($0.count)" }
    }

    mutating func record(_ verdict: SourceVerdict) {
        switch verdict {
        case .eligible:
            return
        case .excluded(let reason):
            excluded += 1
            counts[reason, default: 0] += 1
        case .unknown(let reason):
            unknown += 1
            counts[reason, default: 0] += 1
        }
    }
}

struct Reading {
    struct Device: Equatable {
        let manufacturer: String?
        let model: String?
        let hardware: String?
    }

    let start: Date
    let bpm: Double
    let bundle: String
    let product: String?
    let manual: Bool
    let device: Device?
    let sensorLocation: Int?

    init(
        start: Date,
        bpm: Double,
        bundle: String,
        product: String?,
        manual: Bool,
        device: Device? = nil,
        sensorLocation: Int? = nil
    ) {
        self.start = start
        self.bpm = bpm
        self.bundle = bundle
        self.product = product
        self.manual = manual
        self.device = device
        self.sensorLocation = sensorLocation
    }

    private static let watchModelPattern = #"^Watch[0-9]+,[0-9]+$"#
    private static let nonWatchAppleProductPrefixes = [
        "iPhone", "iPad", "Mac", "RealityDevice", "AppleTV",
    ]
    private static let nonSensorAppleBundles: Set<String> = [
        "com.apple.Health",
        "com.apple.shortcuts",
    ]

    private static func matchesWatchModel(_ value: String?) -> Bool {
        guard let value else { return false }
        return value.range(of: watchModelPattern, options: .regularExpression) != nil
    }

    private static func isNonSensorAppleBundle(_ bundle: String) -> Bool {
        nonSensorAppleBundles.contains(bundle) || bundle.hasPrefix("com.apple.shortcuts.")
    }

    var valid: Bool { !manual && bpm.isFinite && bpm > 0 && bpm <= 300 }

    var timestamp: String { utcTimestamp(start) }

    // Three-way conservative provenance check:
    // - .eligible: consistent Apple Watch source and device metadata only (never display names)
    // - .unknown: missing, partial, or unverified provenance (kept out of Watch comparisons/exports)
    // - .excluded: invalid BPM, manual entry, third-party app, or contradictory device/sensor metadata
    var verdict: SourceVerdict {
        guard bpm.isFinite && bpm > 0 && bpm <= 300 else { return .excluded(.invalidBPM) }
        guard !manual else { return .excluded(.manualEntry) }
        guard !bundle.isEmpty else { return .unknown(.missingSourceOrProduct) }
        guard bundle.hasPrefix("com.apple.") else { return .excluded(.nonWatchSource) }
        if Self.isNonSensorAppleBundle(bundle) { return .excluded(.nonWatchSource) }

        // HKHeartRateSensorLocation raw values: 0 = .other, 2 = .wrist; 1/3/4/5/6 are non-wrist.
        if let loc = sensorLocation, loc != 2 && loc != 0 {
            return .excluded(.otherDeviceOrSensor)
        }

        if let device {
            if let mfg = device.manufacturer, mfg != "Apple Inc." {
                return .excluded(.otherDeviceOrSensor)
            }
            if let model = device.model, model != "Watch" {
                return .excluded(.otherDeviceOrSensor)
            }
            if let hardware = device.hardware, !Self.matchesWatchModel(hardware) {
                return .excluded(.otherDeviceOrSensor)
            }
        }

        guard let product, !product.isEmpty else { return .unknown(.missingSourceOrProduct) }
        if !Self.matchesWatchModel(product) {
            if Self.nonWatchAppleProductPrefixes.contains(where: { product.hasPrefix($0) }) {
                return .excluded(.otherDeviceOrSensor)
            }
            return .unknown(.uncertainMetadata)
        }

        guard let device,
              device.manufacturer == "Apple Inc.",
              device.model == "Watch",
              let hardware = device.hardware,
              Self.matchesWatchModel(hardware)
        else {
            return .unknown(.missingOrPartialDevice)
        }

        if hardware != product { return .unknown(.uncertainMetadata) }
        if sensorLocation == 0 { return .unknown(.uncertainMetadata) }
        if !bundle.hasPrefix("com.apple.health.") { return .unknown(.unverifiedAppleSource) }
        return .eligible
    }

    var isWatch: Bool { verdict == .eligible }

    var frame: Data? {
        guard verdict == .eligible else { return nil }
        return sampleFrame(timestamp, bpm)
    }
}

struct Preview {
    let interval: DateInterval
    private(set) var rows: [String] = []
    private(set) var exclusions = ExclusionSummary()
    private(set) var longestGap: TimeInterval = 0

    var excluded: Int { exclusions.excluded }
    var unknown: Int { exclusions.unknown }

    init(interval: DateInterval, readings: [Reading]) {
        self.interval = interval
        var previous = interval.start
        for reading in readings.sorted(by: { $0.start < $1.start }) {
            guard interval.contains(reading.start), reading.start < interval.end else { continue }
            guard reading.verdict == .eligible else {
                exclusions.record(reading.verdict)
                continue
            }
            longestGap = max(longestGap, reading.start.timeIntervalSince(previous))
            previous = reading.start
            var value = String(reading.bpm)
            if value.hasSuffix(".0") { value.removeLast(2) }
            rows.append("\(reading.timestamp),\(value)")
        }
        longestGap = max(longestGap, interval.end.timeIntervalSince(previous))
    }

    static let header = "timestamp_utc,bpm"

    var csv: Data? {
        guard !rows.isEmpty else { return nil }
        return Data((([Self.header] + rows).joined(separator: "\n") + "\n").utf8)
    }
}
