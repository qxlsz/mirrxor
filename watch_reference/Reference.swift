import Foundation

struct Reading {
    let start: Date
    let bpm: Double
    let bundle: String
    let product: String?
    let manual: Bool

    var valid: Bool { !manual && bpm.isFinite && bpm > 0 && bpm <= 300 }

    var timestamp: String {
        let utc = ISO8601DateFormatter()
        utc.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return utc.string(from: start)
    }

    var frame: Data? {
        guard valid, isWatch else { return nil }
        return Data("{\"timestamp_utc\":\"\(timestamp)\",\"bpm\":\(bpm)}\n".utf8)
    }

    // Require both an Apple source and Watch hardware, never a display name.
    var isWatch: Bool {
        bundle.hasPrefix("com.apple.") &&
        product?.range(of: #"^Watch[0-9]+,[0-9]+$"#, options: .regularExpression) != nil
    }
}

struct Preview {
    let interval: DateInterval
    private(set) var rows: [String] = []
    private(set) var unverified = 0
    private(set) var excluded = 0
    private(set) var longestGap: TimeInterval = 0

    init(interval: DateInterval, readings: [Reading]) {
        self.interval = interval
        var previous = interval.start
        for reading in readings.sorted(by: { $0.start < $1.start }) {
            guard interval.contains(reading.start), reading.start < interval.end else { continue }
            guard reading.valid else {
                excluded += 1
                continue
            }
            guard reading.isWatch else {
                unverified += 1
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
