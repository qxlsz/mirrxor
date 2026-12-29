import Foundation
import Network
import WatchConnectivity

// Synthetic checks for TimedWire.swift. test_bridge.py builds this for Mac Catalyst, so the phone
// side is a real WCSessionDelegate. No Watch, radio, Health or live session is involved.

let types: [String: any TimedMessage.Type] = ["watch": WatchMessage.self, "phone_reply": PhoneReply.self,
                                              "phone_line": PhoneLine.self, "mac_reply": MacReply.self]

/// The message spelled again from its decoded fields, or why it was refused.
func judge<T: TimedMessage>(_ type: T.Type, _ data: Data) -> String {
    do { return String(decoding: try T(timed: data).encoded(), as: UTF8.self) } catch { return "\(error)" }
}

func expect(_ passed: Bool, _ claim: String) {
    if !passed { print("FAILED: \(claim)"); exit(1) }
}

/// The hand-written vectors, messages built field by field, and mutual refusal with the live format.
func checkVectors(_ path: String) throws {
    struct Case: Decodable { let type: String, bytes: String, name, why, note: String? }
    struct Vectors: Decodable { let good, bad: [Case] }
    let vectors = try JSONDecoder().decode(Vectors.self, from: Data(contentsOf: URL(fileURLWithPath: path)))
    for item in vectors.good + vectors.bad {
        let answer = judge(types[item.type]!, Data(item.bytes.utf8))
        expect(answer == item.why ?? item.bytes, "\(item.name ?? item.note!) gave \(answer)")
    }
    let sample = WatchMessage(walk: "00112233445566ff", kind: .sample, sentUs: 7_250_000,
                              wallUnixUs: 1_767_323_052_250_100,
                              heard: .init(phone: "a1b2c3d4e5f60718", sentUs: 7_500_000, gotUs: 5_061_000),
                              sample: .init(id: 1, atUnixUs: 1_767_323_050_125_000, mbpm: 72_500))
    let line = PhoneLine(phone: "a1b2c3d4e5f60718", sentUs: 9_790_000, wallUnixUs: 1_767_323_052_290_000,
                         heard: .init(mac: "0f1e2d3c4b5a6978", sentUs: 12_001_000, gotUs: 7_412_000),
                         relay: .init(gotUs: 9_788_000, message: sample))
    for (name, data) in [("sample", try sample.encoded()), ("relayed sample", try line.encoded()),
                         ("reply", try PhoneReply(phone: "a1b2c3d4e5f60718", sentUs: 2_500_000).encoded()),
                         ("answer", try MacReply(mac: "0f1e2d3c4b5a6978", sentUs: 12_001_000).encoded())] {
        expect(vectors.good.first { $0.name == name }?.bytes == String(decoding: data, as: UTF8.self), "built \(name)")
    }
    // The live gate and the timed decoder refuse each other's messages.
    var gate = WorkoutGate(opened: Date())
    expect(gate.receive(try sample.encoded(), now: Date()) == .reject && gate.id == nil, "live gate refuses a timed message")
    let live = WorkoutMessage(UUID(), .begin).encoded!
    expect(judge(WatchMessage.self, live) == "malformed", "timed decoder refuses a live message")
    expect(judge(PhoneLine.self, sampleFrame(utcTimestamp(Date()), 72.5)) == "malformed", "timed decoder refuses a live line")
    // Two sessions never share a clock, and a pair is one moment.
    let first = SessionClock(), second = SessionClock()
    expect(first.id != second.id && first.id.count == 16, "clock IDs")
    let pair = first.pair()
    expect(pair.sentUs < 1_000_000 && abs(pair.wallUnixUs - unixMicroseconds(Date())) < 100_000, "clock pair")
    print("\(vectors.good.count) good and \(vectors.bad.count) bad vectors agree")
}

/// The phone end of both hops. Both stamps are taken before anything else happens.
final class Phone: NSObject, WCSessionDelegate {
    private let clock = SessionClock(), link: NWConnection
    private let work = DispatchQueue(label: "phone") // stands in for the main actor
    private var heard: PhoneLine.Heard?, buffer = Data()

    init(_ link: NWConnection) { self.link = link }

    func session(_ session: WCSession, didReceiveMessageData data: Data, replyHandler: @escaping (Data) -> Void) {
        let got = clock.elapsed
        work.async { [self] in
            guard let message = try? WatchMessage(timed: data) else { return replyHandler(Data([0])) }
            replyHandler(try! PhoneReply(phone: clock.id, sentUs: clock.elapsed).encoded())
            send(.init(gotUs: got, message: message))
        }
    }

    private func send(_ relay: PhoneLine.Relay?) {
        let (sent, wall) = clock.pair()
        let line = PhoneLine(phone: clock.id, sentUs: sent, wallUnixUs: wall, heard: heard, relay: relay)
        link.send(content: try! line.encoded() + Data("\n".utf8), completion: .contentProcessed { if $0 != nil { exit(3) } })
    }

    func listen() {
        link.receive(minimumIncompleteLength: 1, maximumLength: 4096) { [self] data, _, ended, error in
            let got = clock.elapsed
            guard let data, !ended, error == nil else { return }
            work.async { [self] in
                buffer += data
                while let end = buffer.firstIndex(of: 10) {
                    let reply = try! MacReply(timed: Data(buffer[..<end]))
                    heard = .init(mac: reply.mac, sentUs: reply.sentUs, gotUs: got)
                    buffer = Data(buffer[(end + 1)...])
                }
            }
            listen()
        }
    }

    func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {}
    func sessionDidBecomeInactive(_ session: WCSession) {}
    func sessionDidDeactivate(_ session: WCSession) {}
}

/// The Watch and its radio, modelled. Messages keep their order each way and take the given time.
final class Watch {
    private let clock = SessionClock(), phone: Phone, up, down: Double
    private let there = DispatchQueue(label: "to phone"), back = DispatchQueue(label: "to Watch"), lock = NSLock()
    private var heard: WatchMessage.Heard?
    var lead: Double // seconds this wall clock runs ahead of the phone's

    init(_ phone: Phone, up: Double, down: Double, lead: Double) {
        (self.phone, self.up, self.down, self.lead) = (phone, up, down, lead)
    }

    func date() -> Date { Date().addingTimeInterval(lead) }

    func send(_ kind: WatchMessage.Kind, _ sample: WatchMessage.Sample? = nil) {
        let (sent, wall) = clock.pair(date: date)
        let data = try! WatchMessage(walk: clock.id, kind: kind, sentUs: sent, wallUnixUs: wall,
                                     heard: lock.withLock { heard }, sample: sample).encoded()
        there.async { [self] in
            Thread.sleep(forTimeInterval: up * .random(in: 0.7...1))
            phone.session(.default, didReceiveMessageData: data) { reply in
                self.back.async { [self] in
                    Thread.sleep(forTimeInterval: down * .random(in: 0.7...1))
                    let got = clock.elapsed
                    let reply = try! PhoneReply(timed: reply)
                    lock.withLock { heard = .init(phone: reply.phone, sentUs: reply.sentUs, gotUs: got) }
                }
            }
        }
    }
}

/// Reads a pairing link, relays readings over pinned TLS, then prints when each was truly measured.
func runSession(up: Double, down: Double, lead: Double, step: Double) {
    let url = URL(string: readLine()!)!
    let link = Pairing.connection(host: "127.0.0.1", port: UInt16(url.port!), pin: url.pathComponents[1])
    link.stateUpdateHandler = { state in
        switch state {
        case .ready:
            link.send(content: Data((url.pathComponents[2] + "\n").utf8), completion: .idempotent)
            link.receive(minimumIncompleteLength: 3, maximumLength: 3) { data, _, _, _ in
                guard data == Data("OK\n".utf8) else { exit(2) }
                let phone = Phone(link)
                phone.listen()
                Thread.detachNewThread { walk(Watch(phone, up: up, down: down, lead: lead), step: step) }
            }
        case .waiting, .failed: exit(4)
        default: break
        }
    }
    link.start(queue: DispatchQueue(label: "link"))
    dispatchMain()
}

func walk(_ watch: Watch, step: Double) {
    var truth: [[Int64]] = []
    watch.send(.hello)
    Thread.sleep(forTimeInterval: 0.7)
    watch.send(.begin)
    for id in Int64(1)...12 {
        Thread.sleep(forTimeInterval: 0.1)
        watch.send(.check)
        var before: UInt64 = 0, date = Date()
        repeat { // the true time and the Watch's date for it, read as one moment
            before = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW)
            date = watch.date()
        } while clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) - before > 200_000
        truth.append([id, Int64(before)])
        Thread.sleep(forTimeInterval: 0.05)
        if id == 7 { watch.lead += step } // the Watch clock jumps between measuring and sending
        let sample = WatchMessage.Sample(id: id, atUnixUs: unixMicroseconds(date), mbpm: 60_000 + id * 1_000)
        watch.send(.sample, sample)
        if id % 3 == 0 { watch.send(.sample, sample) } // the same measurement again, with new send stamps
    }
    Thread.sleep(forTimeInterval: 0.7)
    watch.send(.end)
    Thread.sleep(forTimeInterval: 0.7)
    print(String(decoding: try! JSONEncoder().encode(truth), as: UTF8.self))
    fflush(stdout)
    exit(0)
}

let words = Array(CommandLine.arguments.dropFirst())
switch words.first {
case "vectors": try checkVectors(words[1])
case "judge": // one "type base64" per line in, one verdict per line out
    while let row = readLine()?.split(separator: " ") {
        let type = types[String(row[0])]!, answer = judge(type, Data(base64Encoded: String(row.dropFirst().first ?? ""))!)
        print(answer)
    }
case "session":
    let values = words.dropFirst().map { Double($0)! }
    runSession(up: values[0], down: values[1], lead: values[2], step: values[3])
default: exit(64)
}
