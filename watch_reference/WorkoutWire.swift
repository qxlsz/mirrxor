import Foundation

// Interactive messages only. Never enqueue workout samples for later transfer.
struct WorkoutMessage: Codable {
    enum Kind: String, Codable { case begin, check, sample, end }
    let id: UUID
    let kind: Kind
    let date: Date
    let bpm: Double?

    init(_ id: UUID, _ kind: Kind, at date: Date = Date(), bpm: Double? = nil) {
        self.id = id
        self.kind = kind
        self.date = date
        self.bpm = bpm
    }

    var encoded: Data? { try? JSONEncoder().encode(self) }
}

struct WorkoutGate {
    enum Result: Equatable {
        case reject, ready, skip, ended
        case forward(Date, Data)
    }
    let opened: Date
    private(set) var id: UUID?
    private var began: Date?
    private var newest: String?
    private var closed = false
    private var finished: Set<UUID> = [] // walks whose stop arrived before their start
    private(set) var lastContact: Date?

    init(opened: Date) { self.opened = opened }

    func expired(at now: Date) -> Bool {
        now.timeIntervalSince(opened) >= 900 ||
            lastContact.map { now.timeIntervalSince($0) >= 15 } == true
    }

    mutating func receive(_ bytes: Data, now: Date) -> Result {
        guard !closed, !expired(at: now), bytes.count < 512,
              let message = try? JSONDecoder().decode(WorkoutMessage.self, from: bytes)
        else { return .reject }
        let age = now.timeIntervalSince(message.date)
        if message.kind == .begin {
            guard id == nil, !finished.contains(message.id), message.date >= opened,
                  (0...15).contains(age) else { return .reject }
            id = message.id
            began = message.date
        }
        guard message.id == id, let began else {
            if message.kind == .end { finished.insert(message.id) }
            return .reject
        }
        if message.kind == .end {
            closed = true
            return .ended
        }
        guard message.date >= began, (0...15).contains(age) else {
            return message.kind == .sample ? .skip : .reject
        }
        lastContact = now
        guard message.kind == .sample else { return .ready }
        guard let bpm = message.bpm, bpm.isFinite, bpm > 0, bpm <= 300 else { return .skip }
        let timestamp = utcTimestamp(message.date)
        guard newest.map({ timestamp > $0 }) ?? true else { return .skip }
        newest = timestamp
        return .forward(message.date, sampleFrame(timestamp, bpm))
    }
}

func utcTimestamp(_ date: Date) -> String {
    let utc = ISO8601DateFormatter()
    utc.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return utc.string(from: date)
}

func sampleFrame(_ timestamp: String, _ bpm: Double) -> Data {
    Data("{\"timestamp_utc\":\"\(timestamp)\",\"bpm\":\(bpm)}\n".utf8)
}
