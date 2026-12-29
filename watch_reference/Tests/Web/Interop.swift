import Foundation

@main
struct Interop {
    @MainActor static func main() async throws {
        guard let link = readLine(), let pair = WebPairing(link) else { fatalError("Invalid fixture") }
        let now = Date()
        for invalid in ["http://127.0.0.1:8080.example", "http://127.0.0.1:8080@localhost",
                        "http://localhost:9090", "https://example.com", "file://localhost"] {
            precondition(WebPairing(link.replacingOccurrences(of: pair.origin, with: invalid)) == nil)
        }
        precondition(WebPairing(link, now: pair.expires) == nil)
        precondition(WebPairing(link + "&e=0") == nil)
        precondition(WebPairing(link.replacingOccurrences(of: "v=1", with: "v=2")) == nil)
        precondition(WebPairing(link.replacingOccurrences(of: "&k=", with: "&k=+")) == nil)
        precondition(pair.request.url?.absoluteString == "ws://127.0.0.1:8080/relay")
        var ended = false
        var connected = false
        let relay = WebRelay(pair) { _ in ended = true }
        let sample = sampleFrame(utcTimestamp(now), 72.5)
        relay.connect {
            connected = true
            precondition(!relay.send(sample, at: now.addingTimeInterval(-61)))
            precondition(relay.send(sample, at: now))
            precondition(!relay.send(sample, at: now))
        }
        for _ in 0..<100 {
            if ended { break }
            if connected && CommandLine.arguments.last == "stop" {
                try await Task.sleep(for: .milliseconds(300))
                break
            }
            try await Task.sleep(for: .milliseconds(50))
        }
        precondition(connected && ended == (CommandLine.arguments.last == "expiry"))
        relay.stop()
        precondition(!relay.send(sample, at: now))
    }
}
