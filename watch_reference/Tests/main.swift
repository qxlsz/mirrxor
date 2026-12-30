import Foundation
import Network

// Synthetic inputs only. Run from watch_reference with the command in README.md.
let start = ISO8601DateFormatter().date(from: "2026-01-02T03:04:00Z")!
let range = DateInterval(start: start, duration: 60)
let defaultWatchDevice = Reading.Device(manufacturer: "Apple Inc.", model: "Watch", hardware: "Watch7,1")
func sample(
    _ offset: Double,
    _ bpm: Double = 70,
    product: String? = "Watch7,1",
    bundle: String = "com.apple.health.example",
    manual: Bool = false,
    device: Reading.Device? = defaultWatchDevice,
    sensorLocation: Int? = nil
) -> Reading {
    Reading(
        start: start.addingTimeInterval(offset),
        bpm: bpm,
        bundle: bundle,
        product: product,
        manual: manual,
        device: device,
        sensorLocation: sensorLocation
    )
}

let rejected = [
    sample(-1), sample(60), sample(61),
    sample(1, product: nil),
    sample(2, product: "iPhone15,2", device: Reading.Device(manufacturer: "Apple Inc.", model: "iPhone", hardware: "iPhone15,2")),
    sample(3, product: "Watch App"),
    sample(4, bundle: "org.example"),
    sample(5, manual: true),
    sample(6, .nan),
    sample(7, .infinity),
    sample(8, 0),
    sample(9, 301),
    sample(10, device: nil),
    sample(11, device: Reading.Device(manufacturer: "Polar Electro Oy", model: "Polar H10", hardware: "3.1"), sensorLocation: 1),
    sample(12, bundle: "com.apple.HeartRate"),
]
let empty = Preview(interval: range, readings: rejected)
precondition(empty.csv == nil && empty.rows.isEmpty)
precondition(empty.excluded == 8 && empty.unknown == 4 && empty.longestGap == 60)
precondition(empty.exclusions.total == 12)
precondition(empty.exclusions.counts[.invalidBPM] == 4)
precondition(empty.exclusions.counts[.manualEntry] == 1)
precondition(empty.exclusions.counts[.nonWatchSource] == 1)
precondition(empty.exclusions.counts[.otherDeviceOrSensor] == 2)
precondition(empty.exclusions.counts[.missingSourceOrProduct] == 1)
precondition(empty.exclusions.counts[.missingOrPartialDevice] == 1)
precondition(empty.exclusions.counts[.unverifiedAppleSource] == 1)
precondition(empty.exclusions.counts[.uncertainMetadata] == 1)

let preview = Preview(interval: range, readings: rejected + [
    sample(49.750, 73), sample(5.125, 72.5), sample(12.500, 74)
])
let expected = try Data(contentsOf: URL(fileURLWithPath: "example.csv"))
precondition(preview.csv == expected && preview.longestGap == 37.25)
let repeated = Preview(interval: range, readings: [sample(0), sample(0)])
precondition(repeated.rows == Array(repeating: "2026-01-02T03:04:00.000Z,70", count: 2))
let base = "watchref://192.168.1.2:53218/"
let link = base + String(repeating: "a", count: 64) + "/" + String(repeating: "b", count: 32)
precondition(Pairing(link)?.port == 53218)
for invalid in [link + "/", String(link.dropLast()), link.replacingOccurrences(of: "192.168", with: "8.8"),
                link.replacingOccurrences(of: "53218", with: "0"), link + "?host=evil"] {
    precondition(Pairing(invalid) == nil)
}
precondition(rejected.dropFirst(3).allSatisfy { $0.frame == nil })
// Exercise the Watch packet encoder and the iPhone gate before the real TLS hop.
var gate = WorkoutGate(opened: start)
let key = UUID()
func deliver(_ kind: WorkoutMessage.Kind, _ offset: Double, _ now: Double,
             _ bpm: Double? = nil, id: UUID = key) -> WorkoutGate.Result {
    let packet = WorkoutMessage(id, kind, at: start.addingTimeInterval(offset), bpm: bpm)
    return gate.receive(packet.encoded!, now: start.addingTimeInterval(now))
}
precondition(deliver(.sample, 1, 1, 70) == .reject)
precondition(deliver(.begin, 2, 2) == .ready)
precondition(deliver(.begin, 2, 3) == .reject)
precondition(deliver(.sample, 1, 3, 70) == .skip)
precondition(deliver(.sample, 4, 3, 70) == .skip)
precondition(deliver(.sample, 4, 4, 70, id: UUID()) == .reject)
precondition(deliver(.sample, 4, 4, 301) == .skip)
guard case .forward(let measured, let data) = deliver(.sample, 5.125, 8, 72.5) else {
    fatalError("Expected workout sample")
}
precondition(measured == start.addingTimeInterval(5.125))
precondition(data == sample(5.125, 72.5).frame)
precondition(deliver(.sample, 5.125, 9, 72.5) == .skip)
precondition(deliver(.sample, 4.875, 10, 70) == .skip)
precondition(deliver(.check, 20, 20) == .ready)
precondition(deliver(.sample, 6, 22, 70) == .skip)
precondition(gate.expired(at: start.addingTimeInterval(35)))
precondition(deliver(.end, 23, 23) == .ended)
precondition(deliver(.sample, 24, 24, 70) == .reject)
precondition(deliver(.begin, 25, 25) == .reject)
precondition(WorkoutGate(opened: start).expired(at: start.addingTimeInterval(900)))
// A stop that overtakes its start must not admit the finished walk or disturb the next one.
gate = WorkoutGate(opened: start)
let next = UUID()
precondition(deliver(.end, 2, 2) == .reject)
precondition(deliver(.begin, 1, 3) == .reject)
precondition(deliver(.sample, 2, 3, 70) == .reject)
precondition(deliver(.begin, 4, 4, id: next) == .ready)
precondition(deliver(.end, 2, 5) == .reject)
precondition(deliver(.sample, 5, 6, 70, id: next) == .forward(start.addingTimeInterval(5), sample(5).frame!))
precondition(String(decoding: data, as: UTF8.self) ==
    "{\"timestamp_utc\":\"2026-01-02T03:04:05.125Z\",\"bpm\":72.5}\n")

// Only connect to loopback, and only when launched by the integration test.
if CommandLine.arguments.contains("--loopback") {
    let url = URL(string: readLine()!)!
    let pin = url.pathComponents[1]
    let token = url.pathComponents[2]
    let reject = CommandLine.arguments.contains("--wrong-pin")
    let client = Pairing.connection(host: "127.0.0.1", port: UInt16(url.port!),
                                    pin: reject ? String(repeating: "0", count: 64) : pin)
    client.stateUpdateHandler = { state in
        switch state {
        case .ready:
            guard !reject else { exit(1) }
            client.send(content: Data((token + "\n").utf8), completion: .idempotent)
            client.receive(minimumIncompleteLength: 3, maximumLength: 3) { response, _, _, _ in
                guard response == Data("OK\n".utf8) else { exit(2) }
                client.send(content: data + Data("PING\n".utf8), completion: .idempotent)
                client.receive(minimumIncompleteLength: 5, maximumLength: 5) { result, _, _, _ in
                    exit(result == Data("PONG\n".utf8) ? 0 : 3)
                }
            }
        case .waiting(.tls), .failed(.tls): exit(reject ? 0 : 4)
        case .waiting, .failed: exit(5)
        default: break
        }
    }
    client.start(queue: .main)
    dispatchMain()
}
print("Synthetic Watch Reference tests passed")
