import Foundation

// Random synthetic schedules for the real WorkoutGate in virtual time. Run through lifecycle.py.
// Checks use the known origin of every message, never the gate's own state.

struct Dice: RandomNumberGenerator {
    var state: UInt64
    mutating func next() -> UInt64 {
        state &+= 0x9E3779B97F4A7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58476D1CE4E5B9
        z = (z ^ (z >> 27)) &* 0x94D049BB133111EB
        return z ^ (z >> 31)
    }
    mutating func roll(_ low: Double, _ high: Double) -> Double { .random(in: low...high, using: &self) }
    mutating func chance(_ p: Double) -> Bool { roll(0, 1) < p }
}

struct Arm {
    let name: String
    var tidy = false       // pair, walk, stop, with no faults
    var obeys = true       // the Watch acts on replies as IndoorWalk.swift does
    var disordered = false // independent arrival times and repeated deliveries
    var offset = 0.0       // largest Watch clock error in seconds
}

let arms = [
    Arm(name: "undisturbed", tidy: true),
    Arm(name: "ordered link"),
    Arm(name: "disordered link", disordered: true),
    Arm(name: "disordered, clocks apart", disordered: true, offset: 5),
    Arm(name: "disordered, Watch ignores replies", obeys: false, disordered: true, offset: 5)
]

struct Tally: Codable {
    var schedules = 0, readings = 0, forwarded = 0
    var defects: [String: Int] = [:]
    var limits: [String: Int] = [:] // documented in README.md
    mutating func add(_ other: Tally) {
        schedules += other.schedules
        readings += other.readings
        forwarded += other.forwarded
        defects.merge(other.defects, uniquingKeysWith: +)
        limits.merge(other.limits, uniquingKeysWith: +)
    }
}

final class World {
    private struct Event { let time: Double, order: Int, action: () -> Void }
    private let arm: Arm
    private var dice: Dice
    private(set) var tally = Tally(schedules: 1)
    private var events: [Event] = []
    private var count = 0
    private var clock = -900.0 // phone time in seconds, so a first pairing can be near its limit
    private let offset: Double

    init(_ arm: Arm, seed: UInt64) {
        self.arm = arm
        dice = Dice(state: seed)
        offset = arm.offset == 0 ? 0 : dice.roll(-arm.offset, arm.offset)
    }

    private func at(_ time: Double, _ action: @escaping () -> Void) {
        count += 1
        let event = Event(time: time, order: count, action: action)
        let index = events.firstIndex { ($0.time, $0.order) < (event.time, event.order) } ?? events.count
        events.insert(event, at: index) // latest first
    }

    private func date(_ time: Double) -> Date { Date(timeIntervalSince1970: 1_767_323_040 + time) }

    func run() -> Tally {
        if arm.tidy { planTidy() } else { plan() }
        phoneTick(-900 + dice.roll(0, 5))
        while let event = events.popLast(), event.time <= 260 {
            clock = event.time
            event.action()
        }
        events = []
        if arm.tidy, tally.readings != tally.forwarded { flag("undisturbed reading lost") }
        return tally
    }

    // People: pairings on the phone and walks on the Watch.
    private func planTidy() {
        var time = 0.0
        for _ in 0..<3 {
            at(time) { self.pair() }
            time += dice.roll(0.5, 3)
            time = walk(from: time, to: time + dice.roll(3, 50)) + dice.roll(3, 10)
        }
    }

    private func plan() {
        var time = dice.chance(0.2) ? -dice.roll(700, 895) : dice.roll(0, 3)
        for _ in 0..<4 {
            at(time) { self.pair() }
            time = max(time, 0) + dice.roll(1, 70)
            if dice.chance(0.7) { at(time) { self.unpair() } }
            time += dice.roll(0.5, 20)
        }
        time = dice.roll(0, 8)
        for _ in 0..<4 {
            time = walk(from: time, to: time + (dice.chance(0.4) ? dice.roll(0.02, 1.5) : dice.roll(2, 50)))
            time += dice.roll(0.2, 20)
        }
        for _ in 0..<2 where dice.chance(0.5) {
            let start = dice.roll(0, 150)
            outages.append(start...(start + dice.roll(1, 30)))
        }
    }

    private func walk(from start: Double, to end: Double) -> Double {
        var number: Int?
        at(start) { number = self.startWalk() }
        at(end) { if number != nil, self.active == number { self.stopWalk() } }
        return end
    }

    // Watch: a model of IndoorWalk.swift, which cannot be built here.
    private var walks = 0
    private var active: Int?
    private var walking = false
    private var started = 0.0, lastReply = 0.0, latest = 0.0

    private func startWalk() -> Int? {
        guard active == nil else { return nil }
        walks += 1
        active = walks
        walking = false
        lastReply = clock
        send(walks, .begin)
        if active == walks { watchTick(walks) }
        if !arm.obeys { beginWalk(walks) }
        return walks
    }

    private func beginWalk(_ walk: Int) {
        guard active == walk, !walking else { return }
        walking = true
        started = clock
        latest = arm.obeys ? clock : clock - 5 // else include readings from before the start
        heartbeat(walk)
    }

    private func stopWalk() {
        guard let walk = active else { return }
        active = nil
        send(walk, .end)
    }

    private func watchTick(_ walk: Int) {
        at(clock + 5) {
            guard self.active == walk else { return }
            if self.arm.obeys, self.clock - self.lastReply >= 15 { return self.stopWalk() }
            if self.walking {
                if self.clock - self.started >= 900 { return self.stopWalk() }
                self.send(walk, .check)
            }
            self.watchTick(walk)
        }
    }

    private func heartbeat(_ walk: Int) {
        at(clock + dice.roll(0.3, 6)) {
            guard self.active == walk else { return }
            let measured = self.clock - self.dice.roll(0, 2)
            if measured > self.latest + 0.002 { // the gate treats one UTC millisecond as one reading
                self.latest = measured
                self.tally.readings += 1
                self.send(walk, .sample, measured)
            }
            self.heartbeat(walk)
        }
    }

    private func reply(_ walk: Int, _ kind: WorkoutMessage.Kind, _ accepted: Bool) {
        guard arm.obeys, active == walk else { return }
        guard accepted else { return stopWalk() }
        lastReply = clock
        if kind == .begin { beginWalk(walk) }
    }

    // Radio
    private var outages: [ClosedRange<Double>] = []
    private var lastArrival = -900.0

    private func transit() -> Double {
        if arm.tidy || dice.chance(0.75) { return dice.roll(0.02, 0.3) }
        return dice.chance(0.6) ? dice.roll(0.3, 5) : dice.roll(5, 40)
    }

    private func send(_ walk: Int, _ kind: WorkoutMessage.Kind, _ measured: Double? = nil) {
        if arm.obeys, outages.contains(where: { $0.contains(clock) }) { // not reachable
            if kind != .end { stopWalk() }
            return
        }
        let id = UUID(uuidString: String(format: "00000000-0000-4000-8000-%012x", walk))!
        let message = WorkoutMessage(id, kind, at: date((measured ?? clock) + offset),
                                     bpm: kind == .sample ? dice.roll(45, 180) : nil)
        let bytes = message.encoded!
        for copy in 0..<(arm.disordered && dice.chance(0.25) ? Int.random(in: 2...3, using: &dice) : 1) {
            if !arm.tidy, dice.chance(0.03) {
                if copy == 0, kind != .end { at(clock + dice.roll(0.5, 10)) { self.reply(walk, kind, false) } }
                continue
            }
            var arrival = clock + transit()
            for outage in outages where outage.contains(arrival) { arrival = outage.upperBound + dice.roll(0, 0.5) }
            if !arm.disordered {
                arrival = max(arrival, lastArrival)
                lastArrival = arrival
            }
            at(arrival) { self.arrive(walk, message, bytes) }
        }
    }

    // Phone: the same few steps as Relay.swift around the real gate.
    private var gate: WorkoutGate?

    private func pair() {
        guard gate == nil else { return }
        gate = WorkoutGate(opened: date(clock))
        pairing += 1
        opened = clock
        bound = nil
        contact = nil
        newest = nil
        ended = false
    }

    private func unpair() { gate = nil }

    private func phoneTick(_ time: Double) {
        at(time) {
            if self.gate?.expired(at: self.date(self.clock)) == true { self.unpair() }
            self.phoneTick(time + 5)
        }
    }

    private func arrive(_ walk: Int, _ message: WorkoutMessage, _ bytes: Data) {
        let result = gate?.receive(bytes, now: date(clock)) ?? .reject
        judge(walk, message, result)
        // Sometimes leave the gate in place after a stop, as if teardown were late.
        if result == .ended, arm.tidy || dice.chance(0.7) { unpair() }
        if message.kind != .end {
            at(clock + dice.roll(0.02, 0.3)) { self.reply(walk, message.kind, result != .reject) }
        }
    }

    // Judge
    private var pairing = 0
    private var opened = 0.0
    private var bound: (walk: Int, began: Date)?
    private var contact: Double?
    private var newest: Date?
    private var ended = false
    private var finished: [Int: Int] = [:] // walk to the pairing that received its stop, or 0 while unpaired
    private var fed: [Int: Int] = [:]   // walk to the first pairing that forwarded it
    private static let utc: ISO8601DateFormatter = {
        let utc = ISO8601DateFormatter()
        utc.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return utc
    }()

    private func flag(_ defect: String) { tally.defects[defect, default: 0] += 1 }

    // The gate only remembers stops from its own pairing. Otherwise it relies on the Watch clock.
    private func flagFinished(_ walk: Int, _ text: String) {
        if arm.offset > 0, finished[walk] != pairing { tally.limits[text, default: 0] += 1 } else { flag(text) }
    }

    private func judge(_ walk: Int, _ message: WorkoutMessage, _ result: WorkoutGate.Result) {
        let open = gate != nil && !ended && clock - opened < 900 && clock - (contact ?? clock) < 15
        let fresh = (0...15).contains(date(clock).timeIntervalSince(message.date))
        let ours = open && bound?.walk == walk
        let live = ours && fresh && message.date >= bound!.began
        switch (message.kind, result) {
        case (.begin, .ready):
            if finished[walk] != nil { flagFinished(walk, "finished walk admitted") }
            if fed[walk] != nil { flag("walk admitted to a second pairing") }
            if !open || bound != nil || !fresh || message.date < date(opened) { flag("wrong start admitted") }
            bound = (walk, message.date)
            contact = clock
        case (.begin, _):
            if open, let other = bound?.walk, other != walk, finished[other] != nil {
                flagFinished(other, "start refused for a finished walk")
            }
            if open, bound == nil, fresh, message.date >= date(opened), finished[walk] == nil, fed[walk] == nil {
                flag("good message refused")
            }
        case (.sample, .forward(let measured, let frame)):
            tally.forwarded += 1
            if bound?.walk != walk { flag("reading from another walk") }
            if fed[walk, default: pairing] != pairing { flag("reading from a walk of an earlier pairing") }
            if finished[walk] != nil { flag("reading after stop") }
            if !fresh { flag("reading over age or in the future") }
            if message.date < max(bound?.began ?? .distantFuture, date(opened)) { flag("reading before start") }
            if let newest, message.date <= newest { flag("reading repeated or out of order") }
            if !open { flag("reading after expiry") }
            let row = try? JSONSerialization.jsonObject(with: frame) as? [String: Any]
            let stamp = (row?["timestamp_utc"] as? String).flatMap(Self.utc.date(from:)) ?? .distantPast
            if measured != message.date || row?["bpm"] as? Double != message.bpm || frame.last != 10 ||
                abs(stamp.timeIntervalSince(message.date)) >= 0.001 { flag("reading changed") }
            fed[walk] = fed[walk] ?? pairing
            newest = message.date
            contact = clock
        case (.sample, _):
            if live, finished[walk] == nil, message.date > newest ?? .distantPast { flag("good message refused") }
            if live { contact = clock }
        case (.check, .ready):
            if !live { flag("wrong check accepted") }
            contact = clock
        case (.check, _):
            if live, finished[walk] == nil { flag("good message refused") }
        case (.end, .ended):
            if !ours { flag("stop from another walk accepted") }
            ended = true
        case (.end, _):
            if ours { flag("good message refused") }
        }
        if message.kind == .end, finished[walk] == nil { finished[walk] = gate == nil ? 0 : pairing }
    }
}

// Arguments: first seed, number of schedules per arm. Seed ranges can run in separate processes.
let first = UInt64(CommandLine.arguments[1])!, schedules = UInt64(CommandLine.arguments[2])!
var report: [String: Tally] = [:]
for (index, arm) in arms.enumerated() {
    for seed in first..<(first + schedules) {
        autoreleasepool { report[arm.name, default: Tally()].add(World(arm, seed: UInt64(index) << 32 + seed).run()) }
    }
}
let encoder = JSONEncoder()
encoder.outputFormatting = [.sortedKeys]
print(String(decoding: try encoder.encode(report), as: UTF8.self))
