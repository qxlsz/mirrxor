import Foundation

// Timed messages for the Watch to iPhone to Mac path, version 1. Twin of wire.py, which explains
// each clock. A prototype. The live app does not use it.

enum WireError: String, Error { case malformed, version, epoch }

/// The elapsed clock of one walk or one pairing. Make a new one for each and never share it.
struct SessionClock {
    let id = String(format: "%016llx", UInt64.random(in: .min ... .max))
    private let start = ContinuousClock.now // keeps counting in sleep

    /// Microseconds since this session began. Time since boot must not leave the device.
    var elapsed: Int64 {
        let (seconds, attoseconds) = start.duration(to: .now).components
        return seconds * 1_000_000 + attoseconds / 1_000_000_000_000
    }

    /// Both clocks, read within a millisecond of each other.
    func pair(date: () -> Date = { Date() }) -> (sentUs: Int64, wallUnixUs: Int64) {
        while true {
            let before = elapsed, wall = unixMicroseconds(date())
            if elapsed - before < 1_000 { return (before, wall) }
        }
    }
}

func unixMicroseconds(_ date: Date) -> Int64 { Int64((date.timeIntervalSince1970 * 1_000_000).rounded()) }

/// Sent by the Watch with `sendMessageData`.
struct WatchMessage: TimedMessage {
    enum Kind: String, Decodable { case hello, begin, check, sample, end }
    struct Heard: Decodable, Equatable { let phone: String, sentUs, gotUs: Int64 }
    struct Sample: Decodable, Equatable { let id, atUnixUs, mbpm: Int64 } // reuse as it is to send again
    let walk: String, kind: Kind, sentUs, wallUnixUs: Int64
    var heard: Heard? // the last phone reply, and when it arrived
    var sample: Sample?

    var json: String {
        #"{"v":1,"walk":"\#(walk)","kind":"\#(kind.rawValue)","sent_us":\#(sentUs),"wall_unix_us":\#(wallUnixUs)"#
            + (heard.map { #","heard":{"phone":"\#($0.phone)","sent_us":\#($0.sentUs),"got_us":\#($0.gotUs)}"# } ?? "")
            + (sample.map { #","sample":{"id":\#($0.id),"at_unix_us":\#($0.atUnixUs),"mbpm":\#($0.mbpm)}"# } ?? "") + "}"
    }
    var ids: [String] { [walk] + (heard.map { [$0.phone] } ?? []) }
    var elapsed: [Int64] { [sentUs] + (heard.map { [$0.sentUs, $0.gotUs] } ?? []) }
    var walls: [Int64] { [wallUnixUs] + (sample.map { [$0.atUnixUs] } ?? []) }
    var sound: Bool {
        (kind == .sample) == (sample != nil) &&
            sample.map { (1...1_000_000).contains($0.id) && (1...300_000).contains($0.mbpm) } ?? true
    }
}

/// Returned by the phone through the `sendMessageData` reply handler.
struct PhoneReply: TimedMessage {
    let phone: String, sentUs: Int64
    var json: String { #"{"v":1,"phone":"\#(phone)","sent_us":\#(sentUs)}"# }
    var ids: [String] { [phone] }
    var elapsed: [Int64] { [sentUs] }
}

/// Sent by the phone over pinned TLS, followed by a newline.
struct PhoneLine: TimedMessage {
    struct Heard: Decodable, Equatable { let mac: String, sentUs, gotUs: Int64 }
    struct Relay: Decodable, Equatable { let gotUs: Int64, message: WatchMessage }
    let phone: String, sentUs, wallUnixUs: Int64
    var heard: Heard? // the last Mac reply, and when it arrived
    var relay: Relay? // a Watch message, and when it arrived

    var json: String {
        #"{"v":1,"phone":"\#(phone)","sent_us":\#(sentUs),"wall_unix_us":\#(wallUnixUs)"#
            + (heard.map { #","heard":{"mac":"\#($0.mac)","sent_us":\#($0.sentUs),"got_us":\#($0.gotUs)}"# } ?? "")
            + (relay.map { #","relay":{"got_us":\#($0.gotUs),"message":\#($0.message.json)}"# } ?? "") + "}"
    }
    var ids: [String] { [phone] + (heard.map { [$0.mac] } ?? []) + (relay?.message.ids ?? []) }
    var elapsed: [Int64] {
        [sentUs] + (heard.map { [$0.sentUs, $0.gotUs] } ?? []) + (relay.map { [$0.gotUs] + $0.message.elapsed } ?? [])
    }
    var walls: [Int64] { [wallUnixUs] + (relay?.message.walls ?? []) }
    var sound: Bool { relay?.message.sound ?? true }
}

/// Returned by the Mac over the same connection, followed by a newline.
struct MacReply: TimedMessage {
    let mac: String, sentUs: Int64
    var json: String { #"{"v":1,"mac":"\#(mac)","sent_us":\#(sentUs)}"# }
    var ids: [String] { [mac] }
    var elapsed: [Int64] { [sentUs] }
}

protocol TimedMessage: Decodable, Equatable {
    var json: String { get } // the one accepted spelling
    var ids: [String] { get }
    var elapsed: [Int64] { get }
    var walls: [Int64] { get }
    var sound: Bool { get }
}

extension TimedMessage {
    var walls: [Int64] { [] }
    var sound: Bool { true }

    func encoded() throws -> Data {
        let data = Data(json.utf8), times = elapsed + walls
        guard data.count <= 512, sound, times.allSatisfy({ $0 >= 0 }), ids.allSatisfy({
            $0.utf8.count == 16 && $0.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
        }) else { throw WireError.malformed }
        // Elapsed times stay under a day. Wall times lie between 2025 and 2050, counted from 1970.
        guard elapsed.allSatisfy({ $0 < 86_400_000_000 }),
              walls.allSatisfy({ (1_735_689_600_000_000..<2_524_608_000_000_000).contains($0) })
        else { throw WireError.epoch }
        return data
    }

    init(timed data: Data) throws {
        let start = String(decoding: data.prefix(16), as: UTF8.self)
        guard data.count <= 512, start.range(of: #"^\{"v":[0-9]{1,9},"#, options: .regularExpression) != nil
        else { throw WireError.malformed }
        guard start.hasPrefix(#"{"v":1,"#) else { throw WireError.version }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        guard let message = try? decoder.decode(Self.self, from: data), Data(message.json.utf8) == data
        else { throw WireError.malformed }
        _ = try message.encoded()
        self = message
    }
}
