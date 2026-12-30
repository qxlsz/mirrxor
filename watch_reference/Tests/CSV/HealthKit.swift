@_exported import Foundation

// Synthetic HealthKit stand-in compiled only by Tests/csv_checks.py in a temporary directory.
// Lets the unmodified production Swift CSV preview files run with controllable availability,
// delayed/failing requestAuthorization, and both cooperative and delayed non-cooperative
// HKSampleQueryDescriptor completions. No real Health access or hardware is touched.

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

@objcMembers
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

@objcMembers
public final class HKQuantitySample: HKSample, @unchecked Sendable {
    public let quantity: HKQuantity
    public init(
        startDate: Date,
        bpm: Double,
        bundle: String,
        product: String?,
        manual: Bool,
        device: HKDevice? = nil,
        explicitNilDevice: Bool = false,
        sensorLocation: Int? = nil
    ) {
        self.quantity = HKQuantity(bpm: bpm)
        let resolvedDevice: HKDevice?
        if explicitNilDevice {
            resolvedDevice = nil
        } else if let device {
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

public struct FakeHealthError: Error, Sendable {
    public let code: String
    public init(_ code: String) { self.code = code }
}

// Central controller for fake HealthKit availability, authorization, and sample queries.
public final class FakeCSVHealthController: @unchecked Sendable {
    public static let shared = FakeCSVHealthController()

    private let lock = NSLock()
    private var available = true
    private var holdAuth = false
    private var holdQuery = false
    private var cooperativeCancel = false
    private var defaultSamples: [HKQuantitySample] = []

    private var authCounter = 0
    private var queryCounter = 0
    private var authCancelledEntries = 0
    private var queryCancelledEntries = 0

    private var pendingAuths: [Int: CheckedContinuation<Void, Error>] = [:]
    private var pendingQueries: [Int: PendingQuery] = [:]
    private var queryRecords: [Int: QueryRecord] = [:]

    final class PendingQuery: @unchecked Sendable {
        var continuation: CheckedContinuation<[HKQuantitySample], Error>?
        var cancelled = false
    }

    struct QueryRecord {
        let id: Int
        let start: Date?
        let end: Date?
        let strict: Bool
        let cancelledOnEntry: Bool
        var cancelled: Bool
        var resolved: Bool
    }

    public func reset() {
        lock.lock()
        let auths = Array(pendingAuths.values)
        let queries = Array(pendingQueries.values)
        pendingAuths.removeAll()
        pendingQueries.removeAll()
        queryRecords.removeAll()
        available = true
        holdAuth = false
        holdQuery = false
        cooperativeCancel = false
        defaultSamples = []
        authCounter = 0
        queryCounter = 0
        authCancelledEntries = 0
        queryCancelledEntries = 0
        lock.unlock()
        for c in auths { c.resume(throwing: CancellationError()) }
        for q in queries { q.continuation?.resume(throwing: CancellationError()) }
    }

    public func setAvailable(_ value: Bool) {
        lock.lock()
        available = value
        lock.unlock()
    }

    public func isAvailable() -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return available
    }

    public func configure(holdAuth: Bool? = nil, holdQuery: Bool? = nil, cooperativeCancel: Bool? = nil) {
        lock.lock()
        if let holdAuth { self.holdAuth = holdAuth }
        if let holdQuery { self.holdQuery = holdQuery }
        if let cooperativeCancel { self.cooperativeCancel = cooperativeCancel }
        lock.unlock()
    }

    public func setDefaultSamples(_ samples: [HKQuantitySample]) {
        lock.lock()
        defaultSamples = samples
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
        // Real HKHealthStore.requestAuthorization does not cancel when the Swift Task cancels;
        // it resolves later when the user dismisses the permission sheet or the daemon replies.
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            lock.lock()
            pendingAuths[id] = continuation
            lock.unlock()
        }
    }

    public func resolveAuth(_ id: Int, ok: Bool, errorCode: String = "errorAuthorizationDenied") -> Bool {
        lock.lock()
        let continuation = pendingAuths.removeValue(forKey: id)
        lock.unlock()
        guard let continuation else { return false }
        if ok { continuation.resume() }
        else { continuation.resume(throwing: FakeHealthError(errorCode)) }
        return true
    }

    func runSampleQuery(predicate: NSPredicate?) async throws -> [HKQuantitySample] {
        let samplePred = predicate as? FakeSamplePredicate
        let wasCancelled = Task.isCancelled
        let id: Int
        let shouldHold: Bool
        let coop: Bool
        let immediateSamples: [HKQuantitySample]
        lock.lock()
        queryCounter += 1
        id = queryCounter
        if wasCancelled { queryCancelledEntries += 1 }
        shouldHold = holdQuery
        coop = cooperativeCancel
        immediateSamples = defaultSamples
        queryRecords[id] = QueryRecord(
            id: id,
            start: samplePred?.start,
            end: samplePred?.end,
            strict: samplePred?.options.contains(.strictStartDate) == true,
            cancelledOnEntry: wasCancelled,
            cancelled: false,
            resolved: !shouldHold
        )
        lock.unlock()

        if !shouldHold {
            return immediateSamples
        }

        let box = PendingQuery()
        if coop {
            return try await withTaskCancellationHandler {
                try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<[HKQuantitySample], Error>) in
                    lock.lock()
                    if box.cancelled || Task.isCancelled {
                        box.cancelled = true
                        queryRecords[id]?.cancelled = true
                        queryRecords[id]?.resolved = true
                        lock.unlock()
                        continuation.resume(throwing: CancellationError())
                        return
                    }
                    box.continuation = continuation
                    pendingQueries[id] = box
                    lock.unlock()
                }
            } onCancel: {
                let cont: CheckedContinuation<[HKQuantitySample], Error>?
                self.lock.lock()
                box.cancelled = true
                self.queryRecords[id]?.cancelled = true
                self.queryRecords[id]?.resolved = true
                cont = box.continuation
                box.continuation = nil
                self.pendingQueries.removeValue(forKey: id)
                self.lock.unlock()
                cont?.resume(throwing: CancellationError())
            }
        } else {
            // Non-cooperative daemon completion: ignores Task cancellation and resolves
            // when the test explicitly delivers delayed samples or a delayed error.
            return try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<[HKQuantitySample], Error>) in
                lock.lock()
                box.continuation = continuation
                pendingQueries[id] = box
                lock.unlock()
            }
        }
    }

    public func resolveQuery(_ id: Int, samples: [HKQuantitySample]) -> Bool {
        lock.lock()
        let box = pendingQueries.removeValue(forKey: id)
        let cont = box?.continuation
        box?.continuation = nil
        if cont != nil { queryRecords[id]?.resolved = true }
        lock.unlock()
        guard let cont else { return false }
        cont.resume(returning: samples)
        return true
    }

    public func failQuery(_ id: Int, errorCode: String = "errorDatabaseInaccessible") -> Bool {
        lock.lock()
        let box = pendingQueries.removeValue(forKey: id)
        let cont = box?.continuation
        box?.continuation = nil
        if cont != nil { queryRecords[id]?.resolved = true }
        lock.unlock()
        guard let cont else { return false }
        cont.resume(throwing: FakeHealthError(errorCode))
        return true
    }

    public func snapshot() -> [String: Any] {
        lock.lock()
        defer { lock.unlock() }
        let queries: [[String: Any]] = queryRecords.keys.sorted().map { id in
            let r = queryRecords[id]!
            var item: [String: Any] = [
                "id": id,
                "strict": r.strict,
                "cancelled_on_entry": r.cancelledOnEntry,
                "cancelled": r.cancelled,
                "resolved": r.resolved,
            ]
            if let s = r.start, let e = r.end {
                item["start"] = s.timeIntervalSince1970
                item["end"] = e.timeIntervalSince1970
                item["duration"] = e.timeIntervalSince(s)
            }
            return item
        }
        return [
            "available": available,
            "auth_calls": authCounter,
            "auth_cancelled_entries": authCancelledEntries,
            "pending_auths": pendingAuths.keys.sorted(),
            "query_calls": queryCounter,
            "query_cancelled_entries": queryCancelledEntries,
            "pending_queries": pendingQueries.keys.sorted(),
            "queries": queries,
        ]
    }
}

public final class HKHealthStore: @unchecked Sendable {
    public init() {}
    public static func isHealthDataAvailable() -> Bool {
        FakeCSVHealthController.shared.isAvailable()
    }
    public func requestAuthorization(toShare: Set<HKSampleType>, read: Set<HKObjectType>) async throws {
        try await FakeCSVHealthController.shared.requestAuth()
    }
}

public struct HKSampleQueryDescriptor<Sample: HKSample>: Sendable {
    public let predicates: [HKSamplePredicate<Sample>]

    public init(predicates: [HKSamplePredicate<Sample>], sortDescriptors: [SortDescriptor<Sample>]) {
        self.predicates = predicates
    }

    public func result(for store: HKHealthStore) async throws -> [Sample] {
        let samples = try await FakeCSVHealthController.shared.runSampleQuery(
            predicate: predicates.first?.predicate
        )
        return samples as! [Sample]
    }
}
