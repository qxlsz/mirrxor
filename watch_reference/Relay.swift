import HealthKit
import Network
import SwiftUI

protocol RelayTransport: AnyObject {
    var onState: ((NWConnection.State) -> Void)? { get set }
    func start()
    func send(_ data: Data, completion: @escaping (NWError?) -> Void)
    func receive(length: Int, completion: @escaping (Data?, Bool, NWError?) -> Void)
    func cancel()
    func forceCancel()
}

private final class NWRelayTransport: RelayTransport {
    private let raw: NWConnection

    var onState: ((NWConnection.State) -> Void)? {
        get { raw.stateUpdateHandler }
        set { raw.stateUpdateHandler = newValue }
    }

    init(_ raw: NWConnection) { self.raw = raw }

    func start() { raw.start(queue: .main) }

    func send(_ data: Data, completion: @escaping (NWError?) -> Void) {
        raw.send(content: data, completion: .contentProcessed(completion))
    }

    func receive(length: Int, completion: @escaping (Data?, Bool, NWError?) -> Void) {
        raw.receive(minimumIncompleteLength: length, maximumLength: length) { data, _, ended, error in
            completion(data, ended, error)
        }
    }

    func cancel() { raw.cancel() }
    func forceCancel() { raw.forceCancel() }
}

enum LinkFailure: String, Equatable {
    case reused
    case expired
    case refused
    case unreachable
    case transient
}

@MainActor
final class Relay: ObservableObject {
    typealias TransportFactory = (Pairing) -> RelayTransport

    @Published private(set) var active = false
    @Published private(set) var status = ""
    @Published private(set) var sent = 0
    @Published private(set) var skipped = 0
    @Published private(set) var exclusions = ExclusionSummary()
    @Published private(set) var latest: Date?
    @Published private(set) var lastFailure: LinkFailure?
    private let connectTimeout: TimeInterval
    private let makeTransport: TransportFactory
    private var web: WebRelay?
    private var connection: RelayTransport?
    private var task: Task<Void, Never>?
    private var connectTask: Task<Void, Never>?
    private var deadline = Date.distantPast
    private var lastResponse = Date.distantPast
    private var connected = false
    private var handshakeSent = false
    private var sawTransientWait = false
    private var workout = false
    private var gate: WorkoutGate?
    private var currentFingerprint: Data?
    private var usedLinks: Set<Data> = []
    private var usedOrder: [Data] = []
    #if os(iOS)
    private let bridge = PhoneBridge()
    #endif

    init(
        connectTimeout: TimeInterval = 5,
        makeTransport: @escaping TransportFactory = {
            NWRelayTransport(Pairing.connection(host: $0.host, port: $0.port, pin: $0.pin))
        }
    ) {
        self.connectTimeout = connectTimeout
        self.makeTransport = makeTransport
    }

    func stop(_ message: String = "Stopped") {
        web?.stop()
        web = nil
        gate = nil
        task?.cancel()
        task = nil
        connectTask?.cancel()
        connectTask = nil
        connection?.forceCancel() // cancel() would still send readings held back by a stalled network
        connection = nil
        connected = false
        handshakeSent = false
        sawTransientWait = false
        currentFingerprint = nil
        lastFailure = nil
        active = false
        status = message
    }

    func start(_ text: String, workout: Bool, browser: Bool = false) {
        guard !active else { return }
        let pairing: Pairing?
        if browser {
            guard let link = WebPairing(text) else {
                lastFailure = nil
                status = "Use a fresh QR from the configured dashboard."
                return
            }
            web = WebRelay(link) { [weak self] reason in self?.stop(reason) }
            pairing = nil
        } else {
            guard let macPairing = Pairing(text) else {
                lastFailure = nil
                status = "Paste a fresh pairing link from a Mac on a private IPv4 network."
                return
            }
            let fingerprint = macPairing.fingerprint
            if usedLinks.contains(fingerprint) {
                lastFailure = .reused
                status = Self.message(for: .reused)
                return
            }
            pairing = macPairing
        }
        active = true
        self.workout = workout
        sent = 0
        skipped = 0
        exclusions = ExclusionSummary()
        latest = nil
        lastFailure = nil
        currentFingerprint = pairing?.fingerprint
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

    private func fail(_ failure: LinkFailure, detail: String? = nil) {
        stop(Self.message(for: failure, detail: detail))
        lastFailure = failure
    }

    private func recordUsed(_ fingerprint: Data) {
        guard usedLinks.insert(fingerprint).inserted else { return }
        usedOrder.append(fingerprint)
        if usedOrder.count > 64 {
            let evicted = usedOrder.removeFirst()
            usedLinks.remove(evicted)
        }
    }

    private static func isUnreachable(_ code: POSIXErrorCode) -> Bool {
        switch code {
        case .EHOSTUNREACH, .ENETUNREACH, .EHOSTDOWN, .ENETDOWN,
             .EADDRNOTAVAIL, .EPERM, .EACCES:
            return true
        default:
            return false
        }
    }

    private static func classify(_ error: NWError) -> LinkFailure {
        switch error {
        case .tls:
            return .expired
        case .posix(.ECONNREFUSED):
            return .refused
        case .posix(let code) where isUnreachable(code):
            return .unreachable
        case .dns:
            return .unreachable
        default:
            return .transient
        }
    }

    private static func message(for failure: LinkFailure, detail: String? = nil) -> String {
        switch failure {
        case .reused:
            return "This pairing link was already used. Generate a fresh link on your Mac and pair again."
        case .expired:
            if detail == "tls" {
                return "Pairing link no longer matches the Mac certificate. Generate a fresh link on your Mac and pair again."
            }
            return "Pairing link expired or was rejected by the Mac. Generate a fresh link on your Mac and pair again."
        case .refused:
            return "Mac refused the connection. The link may have expired, already been used, or the Mac receiver stopped. Generate a fresh link on your Mac and pair again."
        case .unreachable:
            return "Mac is unreachable on the local network. Check Wi-Fi and Local Network permission, then generate a fresh link on your Mac and pair again."
        case .transient:
            if detail == "timeout" {
                return "Temporary network issue did not clear in time. Check Wi-Fi, generate a fresh link on your Mac, and pair again."
            }
            if detail == "stalled" {
                return "Connection to Mac timed out. Check Wi-Fi and Local Network permission, then generate a fresh link on your Mac and pair again."
            }
            return "Temporary network failure stopped pairing. Check Wi-Fi, generate a fresh link on your Mac, and pair again."
        }
    }

    private func connect(_ pairing: Pairing?, store: HKHealthStore) {
        status = "Connecting securely…"
        guard let pairing else {
            let currentWeb = web
            web?.connect { [weak self] in
                guard let self, self.web === currentWeb else { return }
                self.observe(store, client: nil)
            }
            return
        }
        let client = makeTransport(pairing)
        connection = client
        handshakeSent = false
        sawTransientWait = false
        lastResponse = Date()
        connectTask?.cancel()
        let timeout = connectTimeout
        connectTask = Task { [weak self, weak client] in
            let nanos = UInt64(max(0.01, timeout) * 1_000_000_000)
            do { try await Task.sleep(nanoseconds: nanos) } catch { return }
            guard !Task.isCancelled, let self, let client,
                  self.connection === client, !self.connected else { return }
            self.fail(.transient, detail: self.sawTransientWait ? "timeout" : "stalled")
        }
        client.onState = { [weak self, weak client] state in
            Task { @MainActor in
                guard let self, let client, self.connection === client else { return }
                switch state {
                case .ready:
                    guard !self.connected, !self.handshakeSent else { return }
                    self.handshakeSent = true
                    self.sawTransientWait = false
                    self.status = "Connecting securely…"
                    self.send(Data((pairing.token + "\n").utf8), to: client)
                    self.expect("OK\n", from: client, store: store)
                case .waiting(let error):
                    guard !self.connected else {
                        if case .tls = error { self.fail(.expired, detail: "tls") }
                        return
                    }
                    let kind = Self.classify(error)
                    switch kind {
                    case .transient:
                        self.sawTransientWait = true
                        self.status = "Temporary network issue. Waiting briefly…"
                    case .expired:
                        self.fail(.expired, detail: "tls")
                    case .refused, .unreachable, .reused:
                        self.fail(kind)
                    }
                case .failed(let error):
                    if self.connected {
                        self.stop("Disconnected from Mac. Generate a fresh link on your Mac and pair again.")
                    } else {
                        let kind = Self.classify(error)
                        self.fail(kind, detail: kind == .expired ? "tls" : nil)
                    }
                case .cancelled:
                    self.stop(self.connected
                              ? "Disconnected from Mac. Generate a fresh link on your Mac and pair again."
                              : "Connection cancelled. Generate a fresh link on your Mac and pair again.")
                default: break
                }
            }
        }
        client.start()
    }

    private func send(_ data: Data, to client: RelayTransport) {
        client.send(data) { [weak self, weak client] error in
            guard let error else { return }
            Task { @MainActor in
                guard let self, let client, self.connection === client else { return }
                if self.connected {
                    self.stop("Send failed. Generate a fresh link on your Mac and pair again.")
                } else {
                    switch error {
                    case .tls:
                        self.fail(.expired, detail: "tls")
                    case .posix(.ECONNRESET), .posix(.EPIPE):
                        self.fail(.expired)
                    default:
                        let kind = Self.classify(error)
                        self.fail(kind, detail: kind == .expired ? "tls" : nil)
                    }
                }
            }
        }
    }

    private func expect(_ reply: String, from client: RelayTransport, store: HKHealthStore) {
        let size = reply.utf8.count
        client.receive(length: size) { [weak self, weak client] data, ended, error in
            Task { @MainActor in
                guard let self, let client, self.connection === client else { return }
                guard data == Data(reply.utf8), !ended, error == nil else {
                    if self.connected {
                        self.stop("Disconnected from Mac. Generate a fresh link on your Mac and pair again.")
                    } else if case .tls = error {
                        self.fail(.expired, detail: "tls")
                    } else {
                        self.fail(.expired)
                    }
                    return
                }
                self.lastResponse = Date()
                if !self.connected {
                    self.connectTask?.cancel()
                    self.connectTask = nil
                    if let fingerprint = self.currentFingerprint { self.recordUsed(fingerprint) }
                    self.lastFailure = nil
                    self.observe(store, client: client)
                }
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
        let limit = connected ? 20 : connectTimeout
        if Date().timeIntervalSince(lastResponse) >= limit {
            if connected {
                stop("Connection timed out. Generate a fresh link on your Mac and pair again.")
            } else {
                fail(.transient, detail: sawTransientWait ? "timeout" : "stalled")
            }
        } else if connected {
            if Date() >= deadline { stop("15-minute session ended.") }
            else if gate?.expired(at: Date()) == true { stop("Watch disconnected.") }
            else { send(Data("PING\n".utf8), to: client) }
        }
    }

    private func observe(_ store: HKHealthStore, client: RelayTransport?) {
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
        let currentWeb = web
        let dates = HKQuery.predicateForSamples(withStart: start, end: deadline,
                                               options: .strictStartDate)
        let query = HKAnchoredObjectQueryDescriptor(
            predicates: [.quantitySample(type: HKQuantityType(.heartRate), predicate: dates)],
            anchor: nil
        )
        task = Task {
            guard !Task.isCancelled, connection === client else { return }
            do {
                guard web === currentWeb else { return }
                for try await batch in query.results(for: store) {
                    guard !Task.isCancelled, connection === client else { return }
                    let now = Date()
                    guard web === currentWeb else { return }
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
                if !Task.isCancelled, connection === client, web === currentWeb { stop("Health stream ended.") }
            } catch {
                guard web === currentWeb else { return }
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
