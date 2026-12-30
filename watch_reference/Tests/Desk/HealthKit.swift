@_exported import Foundation

// Synthetic HealthKit stand-in compiled only by Tests/desk.py in a temporary directory.
// Lets the unmodified production Swift files run desk mode with controllable delays,
// queued arrivals after cancellation, errors, and synthetic Watch/non-Watch samples.

public let HKMetadataKeyWasUserEntered = "HKWasUserEntered"
public let HKMetadataKeyHeartRateSensorLocation = "HKHeartRateSensorLocation"

public struct HKQuantityTypeIdentifier: Hashable, Sendable {
    public static let heartRate = HKQuantityTypeIdentifier()
}

public class HKObjectType: NSObject, @unchecked Sendable {}
public class HKSampleType: HKObjectType, @unchecked Sendable {}
public class HKQuantityType: HKSampleType, @unchecked Sendable {
    public let identifier: HKQuantityTypeIdentifier
    public init(_ identifier: HKQuantityTypeIdentifier) { self.identifier = identifier }
}

public struct HKQueryOptions: OptionSet, Sendable {
    public let rawValue: UInt
    public init(rawValue: UInt) { self.rawValue = rawValue }
    public static let strictStartDate = HKQueryOptions(rawValue: 1)
}

public final class FakeSamplePredicate: NSPredicate, @unchecked Sendable {
    public let start: Date?
    public let end: Date?
    public let options: HKQueryOptions
    public init(start: Date?, end: Date?, options: HKQueryOptions) {
        self.start = start
        self.end = end
        self.options = options
        super.init()
    }
    required init?(coder: NSCoder) { fatalError("unused") }
}

public enum HKQuery {
    public static func predicateForSamples(
        withStart start: Date?, end: Date?, options: HKQueryOptions = []
    ) -> NSPredicate {
        FakeSamplePredicate(start: start, end: end, options: options)
    }
}

public struct HKSamplePredicate<Sample>: @unchecked Sendable {
    public let predicate: NSPredicate?
    public static func quantitySample(
        type: HKQuantityType, predicate: NSPredicate? = nil
    ) -> HKSamplePredicate<HKQuantitySample> {
        HKSamplePredicate<HKQuantitySample>(predicate: predicate)
    }
}

public final class HKUnit: @unchecked Sendable {
    public static func count() -> HKUnit { HKUnit() }
    public static func minute() -> HKUnit { HKUnit() }
    public func unitDivided(by unit: HKUnit) -> HKUnit { self }
}

public final class HKQuantity: @unchecked Sendable {
    public let bpm: Double
    public init(bpm: Double) { self.bpm = bpm }
    public func doubleValue(for unit: HKUnit) -> Double { bpm }
}

public final class HKSource: @unchecked Sendable {
    public let bundleIdentifier: String
    public init(bundleIdentifier: String) { self.bundleIdentifier = bundleIdentifier }
}

public final class HKSourceRevision: @unchecked Sendable {
    public let source: HKSource
    public let productType: String?
    public init(bundle: String, product: String?) {
        self.source = HKSource(bundleIdentifier: bundle)
        self.productType = product
    }
}

public final class HKDevice: @unchecked Sendable {
    public let name: String?
    public let manufacturer: String?
    public let model: String?
    public let hardwareVersion: String?
    public init(
        name: String? = "Apple Watch",
        manufacturer: String? = "Apple Inc.",
        model: String? = "Watch",
        hardwareVersion: String? = "Watch7,1"
    ) {
        self.name = name
        self.manufacturer = manufacturer
        self.model = model
        self.hardwareVersion = hardwareVersion
    }
}

public class HKSample: NSObject, @unchecked Sendable {
    public let startDate: Date
    public let sourceRevision: HKSourceRevision
    public let device: HKDevice?
    public let metadata: [String: Any]?
    public init(
        startDate: Date,
        sourceRevision: HKSourceRevision,
        device: HKDevice? = nil,
        metadata: [String: Any]? = nil
    ) {
        self.startDate = startDate
        self.sourceRevision = sourceRevision
        self.device = device
        self.metadata = metadata
    }
}

public final class HKQuantitySample: HKSample, @unchecked Sendable {
    public let quantity: HKQuantity
    public init(
        startDate: Date,
        bpm: Double,
        bundle: String,
        product: String?,
        manual: Bool,
        device: HKDevice? = nil,
        sensorLocation: Int? = nil
    ) {
        self.quantity = HKQuantity(bpm: bpm)
        let resolvedDevice: HKDevice?
        if let device {
            resolvedDevice = device
        } else if let product, product.hasPrefix("Watch"), product.contains(",") {
            resolvedDevice = HKDevice(name: "Apple Watch", manufacturer: "Apple Inc.", model: "Watch", hardwareVersion: product)
        } else {
            resolvedDevice = nil
        }
        var meta: [String: Any] = [:]
        if manual { meta[HKMetadataKeyWasUserEntered] = true }
        if let sensorLocation { meta[HKMetadataKeyHeartRateSensorLocation] = NSNumber(value: sensorLocation) }
        super.init(
            startDate: startDate,
            sourceRevision: HKSourceRevision(bundle: bundle, product: product),
            device: resolvedDevice,
            metadata: meta.isEmpty ? nil : meta
        )
    }
}

public final class HKQueryAnchor: @unchecked Sendable {}
public final class HKDeletedObject: @unchecked Sendable {}

public struct FakeHealthError: Error, Sendable {
    public let message: String
    public init(_ message: String) { self.message = message }
}

// Central controller for fake HealthKit authorization and anchored query streams.
public final class FakeHealthController: @unchecked Sendable {
    public static let shared = FakeHealthController()

    private let lock = NSLock()
    private var holdAuth = false
    private var authCounter = 0
    private var queryCounter = 0
    private var authCancelledEntries = 0
    private var queryCancelledEntries = 0
    private var pendingAuths: [Int: CheckedContinuation<Void, Error>] = [:]
    private var queries: [Int: FakeQuery] = [:]

    public final class FakeQuery: @unchecked Sendable {
        public let id: Int
        public let start: Date?
        public let end: Date?
        public let strict: Bool
        private let lock = NSLock()
        private var queue: [Event] = []
        private var waiter: CheckedContinuation<Event?, Error>?
        private var closed = false
        public private(set) var stopped = false

        enum Event {
            case batch([HKQuantitySample])
            case finish
            case fail(Error)
        }

        init(id: Int, start: Date?, end: Date?, strict: Bool) {
            self.id = id
            self.start = start
            self.end = end
            self.strict = strict
        }

        func enqueue(_ event: Event) {
            let resume: CheckedContinuation<Event?, Error>?
            lock.lock()
            if closed {
                lock.unlock()
                return
            }
            if let current = waiter {
                waiter = nil
                if case .finish = event { closed = true }
                if case .fail = event { closed = true }
                resume = current
            } else {
                queue.append(event)
                resume = nil
            }
            lock.unlock()
            if let resume {
                switch event {
                case .batch: resume.resume(returning: event)
                case .finish: resume.resume(returning: nil)
                case .fail(let error): resume.resume(throwing: error)
                }
            }
        }

        func stop() {
            let resume: CheckedContinuation<Event?, Error>?
            lock.lock()
            stopped = true
            // Mirror real HKAnchoredObjectQueryDescriptor: if a batch was already queued
            // before cancellation, allow the consumer to observe it (with Task.isCancelled == true)
            // when next() is called, while waking any suspended waiter immediately with nil.
            resume = waiter
            waiter = nil
            if queue.isEmpty { closed = true }
            lock.unlock()
            resume?.resume(returning: nil)
        }

        func next() async throws -> [HKQuantitySample]? {
            // Drain already-queued events first (mirrors Apple's HKAnchoredObjectQueryDescriptor
            // delivering a buffered batch even when Task.isCancelled is true).
            lock.lock()
            if !queue.isEmpty {
                let first = queue.removeFirst()
                if stopped && queue.isEmpty { closed = true }
                lock.unlock()
                switch first {
                case .batch(let samples): return samples
                case .finish: return nil
                case .fail(let error): throw error
                }
            }
            if closed || stopped || Task.isCancelled {
                stopped = true
                closed = true
                lock.unlock()
                return nil
            }
            lock.unlock()

            return try await withTaskCancellationHandler {
                let event: Event? = try await withCheckedThrowingContinuation { continuation in
                    lock.lock()
                    if !queue.isEmpty {
                        let first = queue.removeFirst()
                        lock.unlock()
                        switch first {
                        case .batch: continuation.resume(returning: first)
                        case .finish: continuation.resume(returning: nil)
                        case .fail(let error): continuation.resume(throwing: error)
                        }
                        return
                    }
                    if closed || stopped || Task.isCancelled {
                        stopped = true
                        closed = true
                        lock.unlock()
                        continuation.resume(returning: nil)
                        return
                    }
                    waiter = continuation
                    lock.unlock()
                }
                guard let event else { return nil }
                if case .batch(let samples) = event { return samples }
                return nil
            } onCancel: {
                self.stop()
            }
        }
    }

    public func setHoldAuth(_ hold: Bool) {
        lock.lock()
        holdAuth = hold
        lock.unlock()
    }

    func requestAuth() async throws {
        let wasCancelled = Task.isCancelled
        let id: Int
        let shouldHold: Bool
        lock.lock()
        authCounter += 1
        id = authCounter
        if wasCancelled { authCancelledEntries += 1 }
        shouldHold = holdAuth
        lock.unlock()
        if !shouldHold { return }
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            lock.lock()
            pendingAuths[id] = continuation
            lock.unlock()
        }
    }

    public func resolveAuth(_ id: Int, ok: Bool) -> Bool {
        lock.lock()
        let continuation = pendingAuths.removeValue(forKey: id)
        lock.unlock()
        guard let continuation else { return false }
        if ok { continuation.resume() }
        else { continuation.resume(throwing: FakeHealthError("auth failed")) }
        return true
    }

    func openQuery(predicate: NSPredicate?) -> FakeQuery {
        let samplePred = predicate as? FakeSamplePredicate
        let wasCancelled = Task.isCancelled
        lock.lock()
        queryCounter += 1
        let id = queryCounter
        if wasCancelled { queryCancelledEntries += 1 }
        let query = FakeQuery(
            id: id,
            start: samplePred?.start,
            end: samplePred?.end,
            strict: samplePred?.options.contains(.strictStartDate) == true
        )
        queries[id] = query
        lock.unlock()
        return query
    }

    public func deliver(_ queryId: Int, samples: [HKQuantitySample]) -> Bool {
        lock.lock()
        let query = queries[queryId]
        lock.unlock()
        guard let query else { return false }
        query.enqueue(.batch(samples))
        return true
    }

    public func finishQuery(_ queryId: Int) -> Bool {
        lock.lock()
        let query = queries[queryId]
        lock.unlock()
        guard let query else { return false }
        query.enqueue(.finish)
        return true
    }

    public func failQuery(_ queryId: Int, message: String = "health stream error") -> Bool {
        lock.lock()
        let query = queries[queryId]
        lock.unlock()
        guard let query else { return false }
        query.enqueue(.fail(FakeHealthError(message)))
        return true
    }

    public func snapshot() -> [String: Any] {
        lock.lock()
        defer { lock.unlock() }
        let queryList: [[String: Any]] = queries.keys.sorted().map { id in
            let q = queries[id]!
            var item: [String: Any] = ["id": id, "stopped": q.stopped, "strict": q.strict]
            if let s = q.start, let e = q.end {
                item["start"] = s.timeIntervalSince1970
                item["end"] = e.timeIntervalSince1970
                item["duration"] = e.timeIntervalSince(s)
            }
            return item
        }
        return [
            "auth_calls": authCounter,
            "auth_cancelled_entries": authCancelledEntries,
            "pending_auths": pendingAuths.keys.sorted(),
            "query_calls": queryCounter,
            "query_cancelled_entries": queryCancelledEntries,
            "stopped_queries": queries.values.filter(\.stopped).count,
            "queries": queryList,
        ]
    }
}

public final class HKHealthStore: @unchecked Sendable {
    public init() {}
    public static func isHealthDataAvailable() -> Bool { true }
    public func requestAuthorization(toShare: Set<HKSampleType>, read: Set<HKObjectType>) async throws {
        try await FakeHealthController.shared.requestAuth()
    }
}

public struct HKSampleQueryDescriptor<Sample: HKSample> {
    public init(predicates: [HKSamplePredicate<Sample>], sortDescriptors: [SortDescriptor<Sample>]) {}
    public func result(for store: HKHealthStore) async throws -> [Sample] { [] }
}

public struct HKAnchoredObjectQueryDescriptor<Sample: HKSample>: Sendable {
    public let predicates: [HKSamplePredicate<Sample>]
    public let anchor: HKQueryAnchor?

    public struct Result: @unchecked Sendable {
        public let addedSamples: [Sample]
        public let deletedObjects: [HKDeletedObject]
        public let newAnchor: HKQueryAnchor
        public init(addedSamples: [Sample]) {
            self.addedSamples = addedSamples
            self.deletedObjects = []
            self.newAnchor = HKQueryAnchor()
        }
    }

    public struct Results: AsyncSequence, @unchecked Sendable {
        public typealias Element = Result
        let predicate: NSPredicate?

        public struct Iterator: AsyncIteratorProtocol {
            let query: FakeHealthController.FakeQuery
            public mutating func next() async throws -> Result? {
                guard let samples = try await query.next() else { return nil }
                return Result(addedSamples: samples as! [Sample])
            }
        }

        public func makeAsyncIterator() -> Iterator {
            Iterator(query: FakeHealthController.shared.openQuery(predicate: predicate))
        }
    }

    public init(predicates: [HKSamplePredicate<Sample>], anchor: HKQueryAnchor?) {
        self.predicates = predicates
        self.anchor = anchor
    }

    public func results(for store: HKHealthStore) -> Results {
        Results(predicate: predicates.first?.predicate)
    }
}
