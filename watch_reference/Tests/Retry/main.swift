import Foundation
import HealthKit
import Network
import WatchConnectivity

// Injected transport and loopback harness for Relay connection refusal, failure classification,
// bounded cancellation, link privacy, and no-automatic-sharing tests.
// Built in a temporary directory by Tests/retry.py against Tests/Desk/HealthKit.swift.
// Synthetic fixtures and loopback only; no real network probes or Health access.

final class FakeTransport: RelayTransport {
    let id: Int
    let pairing: Pairing
    var onState: ((NWConnection.State) -> Void)?
    private(set) var started = false
    private(set) var cancelCount = 0
    private(set) var forceCancelCount = 0
    private(set) var sentFrames: [String] = []
    private var pendingReceives: [(Int, (Data?, Bool, NWError?) -> Void)] = []
    private var pendingSends: [(Data, (NWError?) -> Void)] = []
    var holdSends = false

    init(id: Int, pairing: Pairing) {
        self.id = id
        self.pairing = pairing
    }

    func start() {
        started = true
    }

    func send(_ data: Data, completion: @escaping (NWError?) -> Void) {
        sentFrames.append(String(decoding: data, as: UTF8.self))
        if holdSends {
            pendingSends.append((data, completion))
        } else {
            completion(nil)
        }
    }

    func receive(length: Int, completion: @escaping (Data?, Bool, NWError?) -> Void) {
        pendingReceives.append((length, completion))
    }

    func cancel() {
        cancelCount += 1
        onState?(.cancelled)
    }

    func forceCancel() {
        forceCancelCount += 1
        onState?(.cancelled)
    }

    func emitState(_ state: NWConnection.State) {
        onState?(state)
    }

    func deliverReceive(text: String?, ended: Bool, error: NWError?) -> Bool {
        guard !pendingReceives.isEmpty else { return false }
        let (_, completion) = pendingReceives.removeFirst()
        completion(text.map { Data($0.utf8) }, ended, error)
        return true
    }

    func completeNextSend(error: NWError?) -> Bool {
        guard !pendingSends.isEmpty else { return false }
        let (_, completion) = pendingSends.removeFirst()
        completion(error)
        return true
    }

    func snapshot() -> [String: Any] {
        [
            "id": id,
            "started": started,
            "cancel_count": cancelCount,
            "force_cancel_count": forceCancelCount,
            "sent_count": sentFrames.count,
            "pending_receives": pendingReceives.count,
            "pending_sends": pendingSends.count,
        ]
    }
}

@MainActor
enum RetryHarness {
    static var mode = "injected"
    static var relay: Relay!
    static var bridge: PhoneBridge!
    static let radio = DispatchQueue(label: "retry-radio")
    static var transports: [FakeTransport] = []
    static var holdSendsForNext = false
    static var walks: [String: UUID] = [:]

    static func configure(mode: String, connectTimeout: Double) {
        self.mode = mode
        transports = []
        holdSendsForNext = false
        walks = [:]
        if mode == "loopback" {
            relay = Relay(connectTimeout: connectTimeout)
        } else {
            relay = Relay(connectTimeout: connectTimeout) { pairing in
                let t = FakeTransport(id: transports.count + 1, pairing: pairing)
                t.holdSends = holdSendsForNext
                holdSendsForNext = false
                transports.append(t)
                return t
            }
        }
        bridge = Mirror(reflecting: relay!).children.first { $0.label == "bridge" }!.value as! PhoneBridge
    }

    static func parseError(_ name: String) -> NWError {
        switch name {
        case "tls": return .tls(-9808)
        case "dns": return .dns(-65554)
        case "ECONNREFUSED": return .posix(.ECONNREFUSED)
        case "EHOSTUNREACH": return .posix(.EHOSTUNREACH)
        case "ENETUNREACH": return .posix(.ENETUNREACH)
        case "EHOSTDOWN": return .posix(.EHOSTDOWN)
        case "ENETDOWN": return .posix(.ENETDOWN)
        case "EADDRNOTAVAIL": return .posix(.EADDRNOTAVAIL)
        case "EPERM": return .posix(.EPERM)
        case "EACCES": return .posix(.EACCES)
        case "EAGAIN": return .posix(.EAGAIN)
        case "ECONNABORTED": return .posix(.ECONNABORTED)
        case "ECONNRESET": return .posix(.ECONNRESET)
        case "ENOBUFS": return .posix(.ENOBUFS)
        case "ETIMEDOUT": return .posix(.ETIMEDOUT)
        case "EPIPE": return .posix(.EPIPE)
        case "ENOTCONN": return .posix(.ENOTCONN)
        default: fatalError("Unknown NWError spec: \(name)")
        }
    }

    // Inspect Relay's stored properties via reflection to verify no raw link secret is retained.
    static func relayContainsSecret(_ needles: [String]) -> [String] {
        var found: [String] = []
        func inspect(_ value: Any, depth: Int) {
            guard depth < 4 else { return }
            if let s = value as? String {
                for n in needles where !n.isEmpty && s.contains(n) { found.append(n) }
                return
            }
            if let d = value as? Data {
                let utf8 = String(decoding: d, as: UTF8.self)
                let hex = d.map { String(format: "%02x", $0) }.joined()
                for n in needles where !n.isEmpty && (utf8.contains(n) || hex.contains(n)) {
                    found.append(n)
                }
                return
            }
            if let set = value as? Set<Data> {
                for item in set { inspect(item, depth: depth + 1) }
                return
            }
            if let arr = value as? [Data] {
                for item in arr { inspect(item, depth: depth + 1) }
                return
            }
            for child in Mirror(reflecting: value).children {
                // Skip FakeTransport closure capture inside makeTransport.
                if child.label == "makeTransport" || child.label == "connection" { continue }
                inspect(child.value, depth: depth + 1)
            }
        }
        inspect(relay!, depth: 0)
        return Array(Set(found)).sorted()
    }

    static func sendWorkout(_ walk: String, _ kind: String, age: Double, bpm: Double?) async -> Int {
        let id = walks[walk] ?? UUID()
        walks[walk] = id
        let date = Date().addingTimeInterval(-age)
        let bytes = WorkoutMessage(id, .init(rawValue: kind)!, at: date, bpm: bpm).encoded!
        let bridge = bridge!, radio = radio
        return await withCheckedContinuation { done in
            radio.async {
                bridge.session(.default, didReceiveMessageData: bytes) { reply in
                    done.resume(returning: Int(reply[0]))
                }
            }
        }
    }

    static func state() -> [String: Any] {
        var out: [String: Any] = [
            "active": relay.active,
            "status": relay.status,
            "sent": relay.sent,
            "skipped": relay.skipped,
            "health": FakeHealthController.shared.snapshot(),
            "transport_count": transports.count,
            "transports": transports.map { $0.snapshot() },
        ]
        if let f = relay.lastFailure {
            out["last_failure"] = f.rawValue
        } else {
            out["last_failure"] = NSNull()
        }
        return out
    }

    static func handle(_ cmd: [String: Any]) async -> [String: Any] {
        let op = cmd["op"] as! String
        var extra: [String: Any] = [:]
        switch op {
        case "init":
            let mode = (cmd["mode"] as? String) ?? "injected"
            let timeout = (cmd["connect_timeout"] as? Double) ?? 5.0
            configure(mode: mode, connectTimeout: timeout)
        case "hold_sends":
            holdSendsForNext = (cmd["hold"] as? Bool) ?? true
        case "start":
            let link = cmd["link"] as! String
            let workout = (cmd["workout"] as? Bool) ?? false
            relay.start(link, workout: workout)
            let waitMs = (cmd["wait_ms"] as? Int) ?? 20
            if waitMs > 0 {
                try? await Task.sleep(for: .milliseconds(waitMs))
            }
        case "emit_state":
            let tid = cmd["id"] as! Int
            let kind = cmd["state"] as! String
            let t = transports[tid - 1]
            switch kind {
            case "preparing": t.emitState(.preparing)
            case "ready": t.emitState(.ready)
            case "cancelled": t.emitState(.cancelled)
            case "waiting": t.emitState(.waiting(parseError(cmd["error"] as! String)))
            case "failed": t.emitState(.failed(parseError(cmd["error"] as! String)))
            default: fatalError("Unknown state: \(kind)")
            }
            try? await Task.sleep(for: .milliseconds((cmd["wait_ms"] as? Int) ?? 20))
        case "deliver_receive":
            let tid = cmd["id"] as! Int
            let t = transports[tid - 1]
            let text = cmd["text"] as? String
            let ended = (cmd["ended"] as? Bool) ?? false
            let err = (cmd["error"] as? String).map(parseError)
            extra["delivered"] = t.deliverReceive(text: text, ended: ended, error: err)
            try? await Task.sleep(for: .milliseconds((cmd["wait_ms"] as? Int) ?? 20))
        case "complete_send":
            let tid = cmd["id"] as! Int
            let t = transports[tid - 1]
            let err = (cmd["error"] as? String).map(parseError)
            extra["completed"] = t.completeNextSend(error: err)
            try? await Task.sleep(for: .milliseconds((cmd["wait_ms"] as? Int) ?? 20))
        case "deliver_sample":
            let qid = cmd["query_id"] as! Int
            let bpm = (cmd["bpm"] as? Double) ?? 72.0
            let sample = HKQuantitySample(
                startDate: Date().addingTimeInterval(-0.005),
                bpm: bpm,
                bundle: "com.apple.health.synthetic",
                product: "Watch7,1",
                manual: false
            )
            extra["delivered"] = FakeHealthController.shared.deliver(qid, samples: [sample])
            try? await Task.sleep(for: .milliseconds(25))
        case "workout_packet":
            let reply = await sendWorkout(
                cmd["walk"] as! String,
                cmd["kind"] as! String,
                age: (cmd["age"] as? Double) ?? 0,
                bpm: cmd["bpm"] as? Double
            )
            extra["reply"] = reply
        case "check_secrets":
            let needles = (cmd["needles"] as? [String]) ?? []
            extra["leaked"] = relayContainsSecret(needles)
        case "stop":
            relay.stop((cmd["reason"] as? String) ?? "Stopped")
            try? await Task.sleep(for: .milliseconds(20))
        case "tick":
            relay.tick()
            try? await Task.sleep(for: .milliseconds(15))
        case "sleep":
            let ms = (cmd["ms"] as? Int) ?? 50
            try? await Task.sleep(for: .milliseconds(ms))
        case "state":
            break
        default:
            extra["error"] = "unknown op: \(op)"
        }
        var out = state()
        for (k, v) in extra { out[k] = v }
        return out
    }
}

Thread.detachNewThread {
    while let line = readLine() {
        let done = DispatchSemaphore(value: 0)
        Task { @MainActor in
            let obj = try! JSONSerialization.jsonObject(with: Data(line.utf8)) as! [String: Any]
            let answer = await RetryHarness.handle(obj)
            print(String(decoding: try! JSONSerialization.data(withJSONObject: answer), as: UTF8.self))
            fflush(stdout)
            done.signal()
        }
        done.wait()
    }
    exit(0)
}
dispatchMain()
