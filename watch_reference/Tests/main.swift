import Foundation
import Network

// Synthetic inputs only. Run from watch_reference with the command in README.md.
let start = ISO8601DateFormatter().date(from: "2026-01-02T03:04:00Z")!
let range = DateInterval(start: start, duration: 60)
func sample(_ offset: Double, _ bpm: Double = 70, product: String? = "Watch7,1",
            bundle: String = "com.apple.health.example", manual: Bool = false) -> Reading {
    Reading(start: start.addingTimeInterval(offset), bpm: bpm,
            bundle: bundle, product: product, manual: manual)
}

let rejected = [
    sample(-1), sample(60), sample(61),
    sample(1, product: nil), sample(2, product: "iPhone15,2"),
    sample(3, product: "Watch App"), sample(4, bundle: "org.example"),
    sample(5, manual: true), sample(6, .nan), sample(7, .infinity), sample(8, 0), sample(9, 301)
]
let empty = Preview(interval: range, readings: rejected)
precondition(empty.csv == nil && empty.rows.isEmpty)
precondition(empty.excluded == 5 && empty.unverified == 4 && empty.longestGap == 60)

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
let data = sample(5.125, 72.5).frame!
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
