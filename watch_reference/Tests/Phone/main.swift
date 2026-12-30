import Foundation
import WatchConnectivity

// Control of the real Relay and PhoneBridge, one JSON array per line. Built for Mac Catalyst by lifecycle.py.
// Synthetic packets go straight to the WCSession delegate method. No Watch, radio or Health access.
@MainActor
enum Phone {
    static let relay = Relay()
    static let bridge = Mirror(reflecting: relay).children.first { $0.label == "bridge" }!.value as! PhoneBridge
    static let radio = DispatchQueue(label: "radio") // WCSession calls its delegate on one serial background queue
    static var walks: [String: UUID] = [:]
    static var packets: [String: Data] = [:]

    // Encode when the Watch would. Sending the same name again repeats the same bytes.
    static func make(_ name: String, _ walk: String, _ kind: String, age: Double, bpm: Double?) -> Date {
        let id = walks[walk] ?? UUID()
        walks[walk] = id
        let date = Date().addingTimeInterval(-age)
        packets[name] = WorkoutMessage(id, .init(rawValue: kind)!, at: date, bpm: bpm).encoded!
        return date
    }

    // Deliver back to back in the given order, without waiting for replies.
    static func send(_ names: [String]) async -> [Int] {
        let batch = names.map { packets[$0]! }, bridge = bridge, radio = radio
        return await withCheckedContinuation { done in
            radio.async {
                var replies = Array(repeating: -1, count: batch.count)
                let group = DispatchGroup()
                for (index, bytes) in batch.enumerated() {
                    group.enter()
                    bridge.session(.default, didReceiveMessageData: bytes) {
                        replies[index] = Int($0[0])
                        group.leave()
                    }
                }
                group.notify(queue: radio) { done.resume(returning: replies) }
            }
        }
    }

    static func handle(_ words: [String]) async -> [String: Any] {
        var answer: [String: Any] = [:]
        switch words[0] {
        case "pair":
            relay.start(words[1], workout: true)
            let limit = Date().addingTimeInterval(words.count > 2 ? Double(words[2])! : 15)
            while relay.active, !relay.status.hasPrefix("Mac connected"), Date() < limit {
                try? await Task.sleep(for: .milliseconds(5))
            }
        case "make":
            let date = make(words[1], words[2], words[3], age: Double(words[4])!,
                            bpm: words.count > 5 ? Double(words[5]) : nil)
            answer["utc"] = utcTimestamp(date)
        case "send":
            answer["replies"] = await send(Array(words.dropFirst()))
        case "stream": // consecutive readings one millisecond or more apart
            let count = Int(words[2])!
            try? await Task.sleep(for: .milliseconds(2 * count))
            let names = (0..<count).map { "\(words[1])-\($0)" }
            answer["utc"] = names.enumerated().map { index, name in
                utcTimestamp(make(name, words[1], "sample", age: 0.0015 * Double(count - index), bpm: 70))
            }
            answer["replies"] = await send(names)
        case "stop": relay.stop()
        case "tick": relay.tick()
        default: break
        }
        answer["active"] = relay.active
        answer["status"] = relay.status
        answer["sent"] = relay.sent
        answer["skipped"] = relay.skipped
        return answer
    }
}

Thread.detachNewThread {
    while let line = readLine() {
        let done = DispatchSemaphore(value: 0)
        Task { @MainActor in
            let answer = await Phone.handle(try! JSONDecoder().decode([String].self, from: Data(line.utf8)))
            print(String(decoding: try! JSONSerialization.data(withJSONObject: answer), as: UTF8.self))
            fflush(stdout)
            done.signal()
        }
        done.wait()
    }
    exit(0)
}
dispatchMain()
