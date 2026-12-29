import HealthKit
import Network
import SwiftUI

@MainActor
final class Relay: ObservableObject {
    @Published private(set) var active = false
    @Published private(set) var status = ""
    @Published private(set) var sent = 0
    @Published private(set) var skipped = 0
    @Published private(set) var latest: Date?
    private var connection: NWConnection?
    private var task: Task<Void, Never>?
    private var deadline = Date.distantPast
    private var lastResponse = Date.distantPast
    private var connected = false

    func stop(_ message: String = "Stopped") {
        task?.cancel()
        task = nil
        connection?.cancel()
        connection = nil
        connected = false
        active = false
        status = message
    }

    func start(_ text: String) {
        guard !active else { return }
        guard let pairing = Pairing(text) else {
            status = "Paste a fresh pairing link from a Mac on a private IPv4 network."
            return
        }
        active = true
        sent = 0
        skipped = 0
        latest = nil
        status = "Requesting read access…"
        task = Task {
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

    private func connect(_ pairing: Pairing, store: HKHealthStore) {
        status = "Connecting securely…"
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
        guard let client = connection else { return }
        if Date().timeIntervalSince(lastResponse) >= 20 {
            stop("Connection timed out. Pair again.")
        } else if connected {
            if Date() >= deadline { stop("15-minute session ended.") }
            else { send(Data("PING\n".utf8), to: client) }
        }
    }

    private func observe(_ store: HKHealthStore, client: NWConnection) {
        connected = true
        status = "Connected · waiting for Watch samples"
        let start = Date()
        deadline = start.addingTimeInterval(900)
        let dates = HKQuery.predicateForSamples(withStart: start, end: deadline,
                                               options: .strictStartDate)
        let query = HKAnchoredObjectQueryDescriptor(
            predicates: [.quantitySample(type: HKQuantityType(.heartRate), predicate: dates)],
            anchor: nil
        )
        task = Task {
            do {
                for try await batch in query.results(for: store) {
                    guard !Task.isCancelled, connection === client else { return }
                    let now = Date()
                    guard now < deadline else { stop("15-minute session ended."); return }
                    for sample in batch.addedSamples {
                        let reading = HealthReader.reading(sample)
                        guard reading.start >= start, reading.start <= now,
                              let data = reading.frame else { skipped += 1; continue }
                        send(data, to: client)
                        latest = max(latest ?? start, reading.start)
                        sent += 1
                        status = "Connected"
                    }
                }
                if !Task.isCancelled { stop("Health stream ended.") }
            } catch {
                if !Task.isCancelled { stop("Health stream unavailable.") }
            }
        }
    }
}
