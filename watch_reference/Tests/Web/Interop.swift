import Foundation

@main
struct Interop {
    private static func checkSyntax(_ link: String, _ pair: WebPairing) {
        let now = Date()
        // WEB_RELAY_HOST -> PUBLIC_ORIGIN (https://mirrxor.com) alignment
        precondition(WebPairing.trustedOrigins(host: "mirrxor.com").contains("https://mirrxor.com"))
        precondition(WebPairing.trustedOrigins(host: "sub.mirrxor.com:8443").contains("https://sub.mirrxor.com:8443"))
        for badHost in ["", "mirrxor.com:443", "mirrxor.com:0", "mirrxor.com:08443",
                        "mirrxor.com:70000", "https://mirrxor.com", "mirrxor.com/",
                        "MIRRXOR.COM", "localhost", "mirrxor.com?x=1"] {
            precondition(!WebPairing.trustedOrigins(host: badHost).contains(where: { $0.hasPrefix("https://") }))
        }
        let prodLink = link.replacingOccurrences(of: pair.origin, with: "https://mirrxor.com")
        guard let prodPair = WebPairing(prodLink, trustedOrigins: ["https://mirrxor.com"]),
              let prodJoin = prodPair.joinRequest else { fatalError("Expected mirrxor.com pairing") }
        precondition(prodPair.origin == "https://mirrxor.com")
        precondition(prodJoin.url?.absoluteString == "https://mirrxor.com/api/join")
        precondition(prodJoin.httpMethod == "POST")
        precondition(prodJoin.value(forHTTPHeaderField: "Origin") == "https://mirrxor.com")
        precondition(prodJoin.value(forHTTPHeaderField: "Content-Type") == "application/json")
        precondition(prodJoin.value(forHTTPHeaderField: "Authorization") == nil)
        precondition(prodJoin.value(forHTTPHeaderField: "X-Session-Id") == nil)

        // Reject untrusted origins, query strings, extra fields, wrong version, bad base64url, bad expiry syntax
        for invalid in ["http://127.0.0.1:8080.example", "http://127.0.0.1:8080@localhost",
                        "http://localhost:9090", "https://example.com", "file://localhost"] {
            precondition(WebPairing(link.replacingOccurrences(of: pair.origin, with: invalid)) == nil)
        }
        precondition(WebPairing(link.replacingOccurrences(of: "/pair#", with: "/pair?a=1#")) == nil)
        precondition(WebPairing(link + "&e=0") == nil)
        precondition(WebPairing(link.replacingOccurrences(of: "v=1", with: "v=2")) == nil)
        precondition(WebPairing(link.replacingOccurrences(of: "&k=", with: "&k=+")) == nil)
        let nonCanonical = String(repeating: "A", count: 42) + "B"
        if let tRange = link.range(of: "&t="), let kRange = link.range(of: "&k="), let eRange = link.range(of: "&e=") {
            let tVal = String(link[tRange.upperBound..<kRange.lowerBound])
            let kVal = String(link[kRange.upperBound..<eRange.lowerBound])
            let eVal = String(link[eRange.upperBound...])
            precondition(WebPairing(link.replacingOccurrences(of: "&t=" + tVal, with: "&t=" + nonCanonical)) == nil)
            precondition(WebPairing(link.replacingOccurrences(of: "&k=" + kVal, with: "&k=" + nonCanonical)) == nil)
            precondition(WebPairing(link.replacingOccurrences(of: "&e=" + eVal, with: "&e=123456789012")) == nil)
            precondition(WebPairing(link.replacingOccurrences(of: "&e=" + eVal, with: "&e=12345678901234")) == nil)
            precondition(WebPairing(link.replacingOccurrences(of: "&e=" + eVal, with: "&e=-123456789012")) == nil)
            // D5 negative & positive clock skew: syntax-only check accepts -30 s, -6 s, +10 s skew
            let farAheadMs = Int64((now.timeIntervalSince1970 + 180) * 1000)
            let pastMs = Int64((now.timeIntervalSince1970 - 10) * 1000)
            precondition(WebPairing(link.replacingOccurrences(of: "&e=" + eVal, with: "&e=\(farAheadMs)")) != nil)
            precondition(WebPairing(link.replacingOccurrences(of: "&e=" + eVal, with: "&e=\(pastMs)")) != nil)
        }

        // HealthKit sample eligibility remains on phone clock [0, 60) s with finite BPM in [25, 250]
        precondition((try? pair.readingBody(bpm: 72.5, date: now, seq: 1, now: now)) != nil)
        precondition((try? pair.readingBody(bpm: 72.5, date: now.addingTimeInterval(-59), seq: 1, now: now)) != nil)
        precondition((try? pair.readingBody(bpm: 72.5, date: now.addingTimeInterval(-60), seq: 1, now: now)) == nil)
        precondition((try? pair.readingBody(bpm: 72.5, date: now.addingTimeInterval(1), seq: 1, now: now)) == nil)
        precondition((try? pair.readingBody(bpm: 24.9, date: now, seq: 1, now: now)) == nil)
        precondition((try? pair.readingBody(bpm: 250.1, date: now, seq: 1, now: now)) == nil)
        precondition((try? pair.readingBody(bpm: .nan, date: now, seq: 1, now: now)) == nil)
        precondition((try? pair.readingBody(bpm: 72.5, date: now, seq: 0, now: now)) == nil)

        // Exact HTTPS paths and headers
        guard let joinReq = pair.joinRequest else { fatalError("Missing joinRequest") }
        precondition(joinReq.url?.absoluteString == pair.origin + "/api/join")
        precondition(joinReq.httpMethod == "POST")
        let dummyCreds = (sessionId: String(repeating: "A", count: 43),
                          token: String(repeating: "A", count: 43))
        guard let pollReq = pair.pollRequest(credentials: dummyCreds),
              let stopReq = pair.stopRequest(credentials: dummyCreds) else { fatalError("Missing poll/stop request") }
        precondition(pollReq.url?.absoluteString == pair.origin + "/api/poll")
        precondition(pollReq.httpMethod == "GET")
        precondition(pollReq.httpBody == nil)
        precondition(pollReq.value(forHTTPHeaderField: "Origin") == pair.origin)
        precondition(pollReq.value(forHTTPHeaderField: "X-Cursor") == "0")
        precondition(pollReq.value(forHTTPHeaderField: "X-Session-Id") == dummyCreds.sessionId)
        precondition(pollReq.value(forHTTPHeaderField: "Authorization") == "Bearer " + dummyCreds.token)
        precondition(stopReq.url?.absoluteString == pair.origin + "/api/stop")
        precondition(stopReq.httpMethod == "POST")
        precondition(stopReq.httpBody == Data("{}".utf8))
    }

    @MainActor static func main() async throws {
        let mode = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "stop"
        guard let link = readLine() else { fatalError("Missing fixture link") }
        guard let pair = WebPairing(link) else { fatalError("Invalid fixture") }

        if mode == "syntax" {
            checkSyntax(link, pair)
            return
        }

        let pollMs = CommandLine.arguments.count > 2 ? (Int(CommandLine.arguments[2]) ?? 8000) : 8000
        var ended = false
        var connected = false
        let relay = WebRelay(pair, pollInterval: .milliseconds(pollMs)) { _ in ended = true }

        switch mode {
        case "stop":
            checkSyntax(link, pair)
            let now = Date()
            let sample1 = sampleFrame(utcTimestamp(now), 72.5)
            let sample2 = sampleFrame(utcTimestamp(now), 74.0)
            relay.connect {
                connected = true
                precondition(!relay.send(sample1, at: now.addingTimeInterval(-61), now: now))
                precondition(!relay.send(sample1, at: now.addingTimeInterval(1), now: now))
                precondition(relay.send(sample1, at: now, now: now))
                // Back-to-back within 210 ms must be rejected locally
                precondition(!relay.send(sample2, at: now, now: now))
            }
            for _ in 0..<100 where !connected && !ended {
                try await Task.sleep(for: .milliseconds(25))
            }
            precondition(connected && !ended)
            // Wait > 210 ms so seq 1 is acked and pacing allows seq 2
            try await Task.sleep(for: .milliseconds(260))
            let t2 = Date()
            precondition(relay.send(sample2, at: t2, now: t2))
            // Wait for viewer to poll frames 1 & 2 and run replay probe before phone stops
            try await Task.sleep(for: .milliseconds(450))
            precondition(!ended)
            relay.stop()
            await relay.finishStop()
            precondition(!relay.send(sample1, at: Date()))

        case "expiry":
            let now = Date()
            let sample = sampleFrame(utcTimestamp(now), 72.5)
            relay.connect {
                connected = true
                precondition(relay.send(sample, at: now, now: now))
            }
            for _ in 0..<120 where !ended {
                try await Task.sleep(for: .milliseconds(30))
            }
            precondition(connected && ended)
            await relay.finishStop()
            precondition(!relay.send(sample, at: Date()))

        case "join_fail":
            relay.connect { connected = true }
            for _ in 0..<100 where !ended {
                try await Task.sleep(for: .milliseconds(25))
            }
            precondition(!connected && ended)
            // Second connect must be a no-op (no retry)
            relay.connect { connected = true }
            try await Task.sleep(for: .milliseconds(100))
            precondition(!connected)

        case "clock_skew":
            // Third arg: offset in milliseconds to simulate phone clock vs viewer clock (-5000 or +5000)
            let offsetMs = CommandLine.arguments.count > 3 ? (Double(CommandLine.arguments[3]) ?? 0) : 0
            let phoneNow = Date().addingTimeInterval(offsetMs / 1000.0)
            let sample = sampleFrame(utcTimestamp(phoneNow), 76.25)
            relay.connect {
                connected = true
                precondition(!relay.send(sample, at: phoneNow.addingTimeInterval(-61), now: phoneNow))
                precondition(relay.send(sample, at: phoneNow, now: phoneNow))
            }
            for _ in 0..<100 where !connected && !ended {
                try await Task.sleep(for: .milliseconds(25))
            }
            precondition(connected && !ended)
            try await Task.sleep(for: .milliseconds(350))
            precondition(!ended)
            relay.stop()
            await relay.finishStop()

        case "viewer_stop":
            relay.connect { connected = true }
            for _ in 0..<100 where !connected && !ended {
                try await Task.sleep(for: .milliseconds(25))
            }
            precondition(connected && !ended)
            for _ in 0..<160 where !ended {
                try await Task.sleep(for: .milliseconds(25))
            }
            precondition(ended)
            precondition(!relay.send(sampleFrame(utcTimestamp(Date()), 70.0), at: Date()))

        case "in_flight":
            let now = Date()
            let sample1 = sampleFrame(utcTimestamp(now), 71.0)
            let sample2 = sampleFrame(utcTimestamp(now), 72.0)
            let sample3 = sampleFrame(utcTimestamp(now), 73.0)
            relay.connect {
                connected = true
                precondition(relay.send(sample1, at: now, now: now))
            }
            for _ in 0..<100 where !connected && !ended {
                try await Task.sleep(for: .milliseconds(25))
            }
            precondition(connected && !ended)
            // Wait 230 ms (> 210 ms rate limit, while server holds seq 1 for 380 ms): must reject because send is in flight
            try await Task.sleep(for: .milliseconds(230))
            precondition(!relay.send(sample2, at: Date()))
            // Wait until seq 1 has been acknowledged, then seq 2 succeeds
            try await Task.sleep(for: .milliseconds(250))
            precondition(!ended)
            precondition(relay.send(sample3, at: Date()))
            try await Task.sleep(for: .milliseconds(200))
            precondition(!ended)
            relay.stop()
            await relay.finishStop()

        case "send_conflict":
            let now = Date()
            let sample = sampleFrame(utcTimestamp(now), 75.0)
            relay.connect {
                connected = true
                precondition(relay.send(sample, at: now, now: now))
            }
            for _ in 0..<100 where !ended {
                try await Task.sleep(for: .milliseconds(25))
            }
            precondition(connected && ended)
            await relay.finishStop()
            precondition(!relay.send(sample, at: Date()))

        default:
            fatalError("Unknown mode")
        }
    }
}
