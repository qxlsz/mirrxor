import HealthKit
import Network
import SwiftUI

@MainActor
final class Relay: ObservableObject {
    @Published private(set) var active = false
    @Published private(set) var status = ""
    @Published private(set) var sent = 0
    @Published private(set) var skipped = 0
    @Published private(set) var exclusions = ExclusionSummary()
    @Published private(set) var latest: Date?
    private var web: WebRelay?
    private var connection: NWConnection?
    private var task: Task<Void, Never>?
    private var deadline = Date.distantPast
    private var lastResponse = Date.distantPast
    private var connected = false
    private var workout = false
    private var gate: WorkoutGate?
    #if os(iOS)
    private let bridge = PhoneBridge()
    #endif

    func stop(_ message: String = "Stopped") {
        web?.stop()
        web = nil
        gate = nil
        task?.cancel()
        task = nil
        connection?.forceCancel() // cancel() would still send readings held back by a stalled network
        connection = nil
        connected = false
        active = false
        status = message
    }

    func start(_ text: String, workout: Bool, browser: Bool = false) {
        guard !active else { return }
        let pairing = browser ? nil : Pairing(text)
        if browser {
            guard let link = WebPairing(text) else {
                status = "Use a fresh QR from the configured dashboard."
                return
            }
            web = WebRelay(link) { [weak self] reason in self?.stop(reason) }
        } else if pairing == nil {
            status = "Paste a fresh pairing link from a Mac on a private IPv4 network."
            return
        }
        active = true
        self.workout = workout
        sent = 0
        skipped = 0
        exclusions = ExclusionSummary()
        latest = nil
        status = "Requesting read access…"
        if workout {
            connect(pairing, store: HKHealthStore())
            return
        }
        task = Task {
            guard !Task.isCancelled else { return }
            let store = HKHealthStore()
            let type = HKQuantityType(.heartRate)
            do {
                try await store.requestAuthorization(toShare: [], read: [type])
                guard !Task.isCancelled else { return }
                connect(pairing, store: store)
            } catch {
                if !Task.isCancelled { stop("Unable to request Health access.") }
            }
        }
    }

    private func connect(_ pairing: Pairing?, store: HKHealthStore) {
        status = "Connecting securely…"
        guard let pairing else {
            web?.connect { [weak self] in self?.observe(store, client: nil) }
            return
        }
        let client = Pairing.connection(host: pairing.host, port: pairing.port, pin: pairing.pin)
        connection = client
        lastResponse = Date()
        client.stateUpdateHandler = { [weak self, weak client] state in
            Task { @MainActor in
                guard let self, let client, self.connection === client else { return }
                switch state {
                case .ready:
                    self.send(Data((pairing.token + "\n").utf8), to: client)
                    self.expect("OK\n", from: client, store: store)
                case .waiting(.tls), .failed, .cancelled:
                    self.stop("Connection failed. Pair again.")
                default: break
                }
            }
        }
        client.start(queue: .main)
    }

    private func send(_ data: Data, to client: NWConnection) {
        client.send(content: data, completion: .contentProcessed { [weak self, weak client] error in
            guard error != nil else { return }
            Task { @MainActor in
                if let self, let client, self.connection === client { self.stop("Send failed.") }
            }
        })
    }

    private func expect(_ reply: String, from client: NWConnection, store: HKHealthStore) {
        let size = reply.utf8.count
        client.receive(minimumIncompleteLength: size, maximumLength: size) {
            [weak self, weak client] data, _, ended, error in
            Task { @MainActor in
                guard let self, let client, self.connection === client else { return }
                guard data == Data(reply.utf8), !ended, error == nil else {
                    self.stop("Disconnected. Pair again.")
                    return
                }
                self.lastResponse = Date()
                if !self.connected { self.observe(store, client: client) }
                self.expect("PONG\n", from: client, store: store)
            }
        }
    }

    func tick() {
        if let web {
            guard connected else { return }
            if gate?.expired(at: Date()) == true { stop("Watch disconnected.") }
            else { web.ping() }
            return
        }
        guard let client = connection else { return }
        if Date().timeIntervalSince(lastResponse) >= 20 {
            stop("Connection timed out. Pair again.")
        } else if connected {
            if Date() >= deadline { stop("15-minute session ended.") }
            else if gate?.expired(at: Date()) == true { stop("Watch disconnected.") }
            else { send(Data("PING\n".utf8), to: client) }
        }
    }

    private func observe(_ store: HKHealthStore, client: NWConnection?) {
        connected = true
        status = "Connected · waiting for Watch samples"
        let start = Date()
        deadline = start.addingTimeInterval(900)
        if workout {
            gate = WorkoutGate(opened: start)
            status = web == nil ? "Mac connected. Start an indoor walk on Watch." : "Browser connected. Start an indoor walk on Watch."
            #if os(iOS)
            bridge.receive = { [weak self] in self?.receiveWorkout($0) ?? false }
            bridge.activate()
            #endif
            return
        }
        let dates = HKQuery.predicateForSamples(withStart: start, end: deadline,
                                               options: .strictStartDate)
        let query = HKAnchoredObjectQueryDescriptor(
            predicates: [.quantitySample(type: HKQuantityType(.heartRate), predicate: dates)],
            anchor: nil
        )
        task = Task {
            guard !Task.isCancelled, connection === client else { return }
            do {
                for try await batch in query.results(for: store) {
                    guard !Task.isCancelled, connection === client else { return }
                    let now = Date()
                    guard now < deadline else { stop("15-minute session ended."); return }
                    guard web != nil || now.timeIntervalSince(lastResponse) < 20 else {
                        stop("Connection timed out. Pair again."); return
                    }
                    for sample in batch.addedSamples {
                        let reading = HealthReader.reading(sample)
                        guard reading.start >= start, reading.start <= now,
                              let data = reading.frame else {
                            skipped += 1
                            if reading.start >= start, reading.start <= now {
                                exclusions.record(reading.verdict)
                            }
                            continue
                        }
                        if let client { send(data, to: client) }
                        else if web?.send(data, at: reading.start) != true {
                            skipped += 1
                            continue
                        }
                        latest = max(latest ?? start, reading.start)
                        sent += 1
                        status = "Connected"
                    }
                }
                if !Task.isCancelled, connection === client { stop("Health stream ended.") }
            } catch {
                if !Task.isCancelled, connection === client { stop("Health stream unavailable.") }
            }
        }
    }

    private func receiveWorkout(_ bytes: Data) -> Bool {
        guard connected, let result = gate?.receive(bytes, now: Date())
        else { return false }
        switch result {
        case .reject: return false
        case .ended: stop("Watch workout ended.")
        case .ready: status = "Watch connected"
        case .skip: skipped += 1
        case .forward(let date, let data):
            if let connection { send(data, to: connection) }
            else if web?.send(data, at: date) != true {
                skipped += 1
                return true
            }
            latest = date
            sent += 1
        }
        return true
    }
}
