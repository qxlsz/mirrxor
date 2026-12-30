import Combine
import Foundation
import HealthKit
import WatchConnectivity

// Control of the real Relay, HealthReader, Reference, WorkoutWire and PhoneBridge in desk mode,
// one JSON object per line. Built for Mac Catalyst by Tests/desk.py against Tests/Desk/HealthKit.swift.
// Synthetic HealthKit callbacks and loopback TLS only. No real Health access or Watch hardware.
@MainActor
enum DeskPhone {
    static let relay = Relay()
    static let bridge = Mirror(reflecting: relay).children.first { $0.label == "bridge" }!.value as! PhoneBridge
    static let radio = DispatchQueue(label: "desk-radio")
    static var walks: [String: UUID] = [:]
    static var stopOnConnected: AnyCancellable?

    struct SampleSpec: Decodable {
        let offset: Double?      // seconds relative to current time (negative = past, positive = future)
        let epoch: Double?       // optional absolute UNIX timestamp
        let bpm: String          // string so we can encode "nan", "inf", numeric values
        let bundle: String?
        let product: String?
        let product_nil: Bool?
        let manual: Bool?
    }

    static func makeSample(_ spec: SampleSpec) -> HKQuantitySample {
        let date: Date
        if let epoch = spec.epoch {
            date = Date(timeIntervalSince1970: epoch)
        } else {
            date = Date().addingTimeInterval(spec.offset ?? 0)
        }
        let bpm: Double
        switch spec.bpm.lowercased() {
        case "nan": bpm = .nan
        case "inf", "+inf", "infinity": bpm = .infinity
        case "-inf", "-infinity": bpm = -.infinity
        default: bpm = Double(spec.bpm)!
        }
        let product: String? = (spec.product_nil == true) ? nil : (spec.product ?? "Watch7,1")
        return HKQuantitySample(
            startDate: date,
            bpm: bpm,
            bundle: spec.bundle ?? "com.apple.health.synthetic",
            product: product,
            manual: spec.manual ?? false
        )
    }

    static func sendWorkout(_ walk: String, _ kind: String, age: Double, bpm: Double?) async -> Int {
        let id = walks[walk] ?? UUID()
        walks[walk] = id
        let date = Date().addingTimeInterval(-age)
        let bytes = WorkoutMessage(id, .init(rawValue: kind)!, at: date, bpm: bpm).encoded!
        let bridge = bridge, radio = radio
        return await withCheckedContinuation { done in
            radio.async {
                bridge.session(.default, didReceiveMessageData: bytes) { reply in
                    done.resume(returning: Int(reply[0]))
                }
            }
        }
    }

    static func state() -> [String: Any] {
        var counts: [String: Int] = [:]
        for entry in relay.exclusions.entries {
            counts[entry.reason.rawValue] = entry.count
        }
        var answer: [String: Any] = [
            "active": relay.active,
            "status": relay.status,
            "sent": relay.sent,
            "skipped": relay.skipped,
            "exclusions_excluded": relay.exclusions.excluded,
            "exclusions_unknown": relay.exclusions.unknown,
            "exclusion_counts": counts,
            "exclusion_lines": relay.exclusions.lines,
            "health": FakeHealthController.shared.snapshot(),
        ]
        if let latest = relay.latest {
            answer["latest"] = utcTimestamp(latest)
            answer["latest_epoch"] = latest.timeIntervalSince1970
        }
        return answer
    }

    static func handle(_ cmd: [String: Any]) async -> [String: Any] {
        let op = cmd["op"] as! String
        var extra: [String: Any] = [:]
        switch op {
        case "auth_mode":
            FakeHealthController.shared.setHoldAuth((cmd["hold"] as? Bool) ?? false)
        case "auth_resolve":
            extra["resolved"] = FakeHealthController.shared.resolveAuth(
                cmd["id"] as! Int, ok: (cmd["ok"] as? Bool) ?? true
            )
            await Task.yield()
        case "start":
            let link = cmd["link"] as! String
            let workout = (cmd["workout"] as? Bool) ?? false
            relay.start(link, workout: workout)
            if (cmd["yield"] as? Bool) ?? true {
                try? await Task.sleep(for: .milliseconds(25))
            }
        case "start_and_stop":
            // Withdraw consent synchronously before the auth Task gets its first MainActor turn.
            let link = cmd["link"] as! String
            let reason = (cmd["reason"] as? String) ?? "Stopped"
            relay.start(link, workout: false)
            relay.stop(reason)
            try? await Task.sleep(for: .milliseconds(50))
        case "pair":
            let link = cmd["link"] as! String
            let workout = (cmd["workout"] as? Bool) ?? false
            let timeout = (cmd["timeout"] as? Double) ?? 15.0
            let expectedPrefix = workout ? "Mac connected" : "Connected"
            let beforeQueries = (FakeHealthController.shared.snapshot()["query_calls"] as? Int) ?? 0
            relay.start(link, workout: workout)
            let limit = Date().addingTimeInterval(timeout)
            while relay.active, Date() < limit {
                let statusReady = relay.status.hasPrefix(expectedPrefix)
                let queriesNow = (FakeHealthController.shared.snapshot()["query_calls"] as? Int) ?? 0
                if statusReady && (workout || queriesNow > beforeQueries) { break }
                try? await Task.sleep(for: .milliseconds(5))
            }
        case "pair_and_stop_before_query":
            // Withdraw consent synchronously when observe() sets status to "Connected ...",
            // right after observe() schedules the HealthKit query Task and before it runs.
            let link = cmd["link"] as! String
            let reason = (cmd["reason"] as? String) ?? "Stopped in background."
            let timeout = (cmd["timeout"] as? Double) ?? 10.0
            var triggered = false
            stopOnConnected = relay.$status.dropFirst().sink { value in
                if !triggered && value.hasPrefix("Connected") {
                    triggered = true
                    relay.stop(reason)
                }
            }
            relay.start(link, workout: false)
            let limit = Date().addingTimeInterval(timeout)
            while !triggered && relay.active && Date() < limit {
                try? await Task.sleep(for: .milliseconds(5))
            }
            try? await Task.sleep(for: .milliseconds(60))
            stopOnConnected?.cancel()
            stopOnConnected = nil
            extra["triggered"] = triggered
        case "deliver":
            let qid = cmd["query_id"] as! Int
            let raw = try! JSONSerialization.data(withJSONObject: cmd["samples"]!)
            let specs = try! JSONDecoder().decode([SampleSpec].self, from: raw)
            let samples = specs.map(makeSample)
            extra["utcs"] = samples.map { utcTimestamp($0.startDate) }
            extra["epochs"] = samples.map { $0.startDate.timeIntervalSince1970 }
            extra["delivered"] = FakeHealthController.shared.deliver(qid, samples: samples)
            try? await Task.sleep(for: .milliseconds((cmd["wait_ms"] as? Int) ?? 30))
        case "deliver_and_stop":
            // Queue a batch and withdraw consent immediately in the same MainActor turn,
            // so the queued batch arrives when Task.isCancelled == true (matching Apple HealthKit).
            let qid = cmd["query_id"] as! Int
            let raw = try! JSONSerialization.data(withJSONObject: cmd["samples"]!)
            let specs = try! JSONDecoder().decode([SampleSpec].self, from: raw)
            let samples = specs.map(makeSample)
            let reason = (cmd["reason"] as? String) ?? "Stopped"
            extra["utcs"] = samples.map { utcTimestamp($0.startDate) }
            extra["delivered"] = FakeHealthController.shared.deliver(qid, samples: samples)
            relay.stop(reason)
            try? await Task.sleep(for: .milliseconds(60))
        case "stream_watch":
            // Emit N valid Watch samples inside the active session window, optionally distinct in ms.
            let qid = cmd["query_id"] as! Int
            let count = cmd["count"] as! Int
            let batchSize = (cmd["batch_size"] as? Int) ?? count
            let distinct = (cmd["distinct"] as? Bool) ?? false
            let now = Date()
            let base: Date
            if distinct {
                try? await Task.sleep(for: .milliseconds(max(30, 2 * count)))
                base = Date().addingTimeInterval(-0.0015 * Double(count))
            } else {
                base = now.addingTimeInterval(-0.005)
            }
            var utcs: [String] = []
            var samples: [HKQuantitySample] = []
            for i in 0..<count {
                let d = distinct ? base.addingTimeInterval(0.0015 * Double(i)) : base
                utcs.append(utcTimestamp(d))
                samples.append(HKQuantitySample(
                    startDate: d, bpm: 70.0 + Double(i % 20),
                    bundle: "com.apple.health.synthetic", product: "Watch7,1", manual: false
                ))
                if samples.count == batchSize {
                    _ = FakeHealthController.shared.deliver(qid, samples: samples)
                    samples.removeAll(keepingCapacity: true)
                }
            }
            if !samples.isEmpty {
                _ = FakeHealthController.shared.deliver(qid, samples: samples)
            }
            try? await Task.sleep(for: .milliseconds(50))
            extra["utcs"] = utcs
        case "finish_query":
            extra["ok"] = FakeHealthController.shared.finishQuery(cmd["query_id"] as! Int)
            try? await Task.sleep(for: .milliseconds(30))
        case "fail_query":
            extra["ok"] = FakeHealthController.shared.failQuery(cmd["query_id"] as! Int)
            try? await Task.sleep(for: .milliseconds(30))
        case "fail_and_restart":
            // Queue an error on query_id, withdraw consent, and immediately start link2 in the
            // same MainActor turn so the old query's catch block runs while session 2 is active.
            let qid = cmd["query_id"] as! Int
            let link = cmd["link"] as! String
            extra["ok"] = FakeHealthController.shared.failQuery(qid)
            relay.stop("Stopped")
            relay.start(link, workout: false)
            let limit = Date().addingTimeInterval(5.0)
            while relay.active, !relay.status.hasPrefix("Connected"), Date() < limit {
                try? await Task.sleep(for: .milliseconds(5))
            }
            try? await Task.sleep(for: .milliseconds(40))
        case "stop":
            relay.stop((cmd["reason"] as? String) ?? "Stopped")
            try? await Task.sleep(for: .milliseconds(25))
        case "tick":
            relay.tick()
            try? await Task.sleep(for: .milliseconds(15))
        case "workout_packet":
            let reply = await sendWorkout(
                cmd["walk"] as! String,
                cmd["kind"] as! String,
                age: (cmd["age"] as? Double) ?? 0,
                bpm: cmd["bpm"] as? Double
            )
            extra["reply"] = reply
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
            let answer = await DeskPhone.handle(obj)
            print(String(decoding: try! JSONSerialization.data(withJSONObject: answer), as: UTF8.self))
            fflush(stdout)
            done.signal()
        }
        done.wait()
    }
    exit(0)
}
dispatchMain()
