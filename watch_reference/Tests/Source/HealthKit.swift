@_exported import Foundation

// Isolated synthetic HealthKit module compiled only by Tests/test_source_provenance.py
// in a temporary directory. Models Apple's documented HKSource, HKSourceRevision, HKDevice,
// HKQuantitySample, HKMetadata keys, HKSampleQueryDescriptor, and HKAnchoredObjectQueryDescriptor
// so unmodified Reference.swift, HealthReader.swift and Relay.swift can be tested offline.

public let HKMetadataKeyWasUserEntered = "HKWasUserEntered"
public let HKMetadataKeyHeartRateSensorLocation = "HKHeartRateSensorLocation"
public let HKMetadataKeyHeartRateMotionContext = "HKHeartRateMotionContext"
public let HKMetadataKeyDeviceName = "HKDeviceName"
public let HKMetadataKeyDeviceManufacturerName = "HKDeviceManufacturerName"
public let HKMetadataKeyExternalUUID = "HKExternalUUID"
public let HKMetadataKeySyncIdentifier = "HKSyncIdentifier"

public enum HKHeartRateSensorLocation: Int, Sendable {
    case other = 0
    case chest = 1
    case wrist = 2
    case finger = 3
    case hand = 4
    case earLobe = 5
    case foot = 6
}

public enum HKHeartRateMotionContext: Int, Sendable {
    case notSet = 0
    case sedentary = 1
    case active = 2
}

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
    public let name: String
    public let bundleIdentifier: String
    public init(name: String, bundleIdentifier: String) {
        self.name = name
        self.bundleIdentifier = bundleIdentifier
    }
}

public final class HKSourceRevision: @unchecked Sendable {
    public let source: HKSource
    public let version: String?
    public let productType: String?
    public let operatingSystemVersion: OperatingSystemVersion
    public init(
        source: HKSource,
        version: String? = nil,
        productType: String? = nil,
        operatingSystemVersion: OperatingSystemVersion = OperatingSystemVersion(
            majorVersion: 11, minorVersion: 0, patchVersion: 0
        )
    ) {
        self.source = source
        self.version = version
        self.productType = productType
        self.operatingSystemVersion = operatingSystemVersion
    }
}

public final class HKDevice: @unchecked Sendable {
    public let name: String?
    public let manufacturer: String?
    public let model: String?
    public let hardwareVersion: String?
    public let firmwareVersion: String?
    public let softwareVersion: String?
    public let localIdentifier: String?
    public let udiDeviceIdentifier: String?

    public init(
        name: String?,
        manufacturer: String?,
        model: String?,
        hardwareVersion: String?,
        firmwareVersion: String? = nil,
        softwareVersion: String? = nil,
        localIdentifier: String? = nil,
        udiDeviceIdentifier: String? = nil
    ) {
        self.name = name
        self.manufacturer = manufacturer
        self.model = model
        self.hardwareVersion = hardwareVersion
        self.firmwareVersion = firmwareVersion
        self.softwareVersion = softwareVersion
        self.localIdentifier = localIdentifier
        self.udiDeviceIdentifier = udiDeviceIdentifier
    }
}

@objc public class HKSample: NSObject, @unchecked Sendable {
    @objc public let startDate: Date
    @objc public let endDate: Date
    public let sourceRevision: HKSourceRevision
    public let device: HKDevice?
    public let metadata: [String: Any]?

    public init(
        startDate: Date,
        endDate: Date? = nil,
        sourceRevision: HKSourceRevision,
        device: HKDevice? = nil,
        metadata: [String: Any]? = nil
    ) {
        self.startDate = startDate
        self.endDate = endDate ?? startDate
        self.sourceRevision = sourceRevision
        self.device = device
        self.metadata = metadata
    }
}

@objc public final class HKQuantitySample: HKSample, @unchecked Sendable {
    public let quantity: HKQuantity
    public init(
        startDate: Date,
        endDate: Date? = nil,
        bpm: Double,
        sourceRevision: HKSourceRevision,
        device: HKDevice? = nil,
        metadata: [String: Any]? = nil
    ) {
        self.quantity = HKQuantity(bpm: bpm)
        super.init(
            startDate: startDate,
            endDate: endDate ?? startDate,
            sourceRevision: sourceRevision,
            device: device,
            metadata: metadata
        )
    }
}

public final class HKQueryAnchor: @unchecked Sendable {}
public final class HKDeletedObject: @unchecked Sendable {}

// Fixture store backing both HKSampleQueryDescriptor (CSV path) and
// HKAnchoredObjectQueryDescriptor (Desk mode path).
public final class SourceFixtureStore: @unchecked Sendable {
    public static let shared = SourceFixtureStore()

    private let lock = NSLock()
    private var sampleQueryItems: [HKQuantitySample] = []
    private var activeQuery: StreamQuery?
    private var queryOpened = false

    public final class StreamQuery: @unchecked Sendable {
        public let start: Date?
        public let end: Date?
        public let strict: Bool
        private let lock = NSLock()
        private var queue: [[HKQuantitySample]] = []
        private var waiter: CheckedContinuation<[HKQuantitySample]?, Never>?
        private var finished = false

        init(start: Date?, end: Date?, strict: Bool) {
            self.start = start
            self.end = end
            self.strict = strict
        }

        func enqueue(_ samples: [HKQuantitySample]) {
            let resume: CheckedContinuation<[HKQuantitySample]?, Never>?
            lock.lock()
            if finished {
                lock.unlock()
                return
            }
            if let w = waiter {
                waiter = nil
                resume = w
            } else {
                queue.append(samples)
                resume = nil
            }
            lock.unlock()
            resume?.resume(returning: samples)
        }

        func finish() {
            let resume: CheckedContinuation<[HKQuantitySample]?, Never>?
            lock.lock()
            finished = true
            resume = waiter
            waiter = nil
            lock.unlock()
            resume?.resume(returning: nil)
        }

        func next() async -> [HKQuantitySample]? {
            lock.lock()
            if !queue.isEmpty {
                let batch = queue.removeFirst()
                lock.unlock()
                return batch
            }
            if finished || Task.isCancelled {
                finished = true
                lock.unlock()
                return nil
            }
            lock.unlock()

            return await withTaskCancellationHandler {
                await withCheckedContinuation { continuation in
                    lock.lock()
                    if !queue.isEmpty {
                        let batch = queue.removeFirst()
                        lock.unlock()
                        continuation.resume(returning: batch)
                        return
                    }
                    if finished || Task.isCancelled {
                        finished = true
                        lock.unlock()
                        continuation.resume(returning: nil)
                        return
                    }
                    waiter = continuation
                    lock.unlock()
                }
            } onCancel: {
                self.finish()
            }
        }
    }

    public func setSampleQuerySamples(_ samples: [HKQuantitySample]) {
        lock.lock()
        sampleQueryItems = samples
        lock.unlock()
    }

    func fetchSampleQuery(predicate: NSPredicate?) -> [HKQuantitySample] {
        lock.lock()
        let items = sampleQueryItems
        lock.unlock()
        guard let pred = predicate as? FakeSamplePredicate else { return items }
        return items.filter { sample in
            if pred.options.contains(.strictStartDate) {
                if let s = pred.start, sample.startDate < s { return false }
                if let e = pred.end, sample.startDate >= e { return false }
            }
            return true
        }
    }

    func openStreamQuery(predicate: NSPredicate?) -> StreamQuery {
        let pred = predicate as? FakeSamplePredicate
        let q = StreamQuery(
            start: pred?.start,
            end: pred?.end,
            strict: pred?.options.contains(.strictStartDate) == true
        )
        lock.lock()
        activeQuery = q
        queryOpened = true
        lock.unlock()
        return q
    }

    public func hasOpenStream() -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return queryOpened && activeQuery != nil
    }

    public func streamStartDate() -> Date? {
        lock.lock()
        defer { lock.unlock() }
        return activeQuery?.start
    }

    public func deliverStreamBatch(_ samples: [HKQuantitySample]) -> Bool {
        lock.lock()
        let q = activeQuery
        lock.unlock()
        guard let q else { return false }
        q.enqueue(samples)
        return true
    }

    public func finishStream() {
        lock.lock()
        let q = activeQuery
        lock.unlock()
        q?.finish()
    }
}

public final class HKHealthStore: @unchecked Sendable {
    public init() {}
    public static func isHealthDataAvailable() -> Bool { true }
    public func requestAuthorization(toShare: Set<HKSampleType>, read: Set<HKObjectType>) async throws {}
}

public struct HKSampleQueryDescriptor<Sample: HKSample> {
    public let predicates: [HKSamplePredicate<Sample>]
    public let sortDescriptors: [SortDescriptor<Sample>]
    public init(predicates: [HKSamplePredicate<Sample>], sortDescriptors: [SortDescriptor<Sample>]) {
        self.predicates = predicates
        self.sortDescriptors = sortDescriptors
    }
    public func result(for store: HKHealthStore) async throws -> [Sample] {
        let samples = SourceFixtureStore.shared.fetchSampleQuery(predicate: predicates.first?.predicate)
        return (samples as! [Sample]).sorted(using: sortDescriptors)
    }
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
            let query: SourceFixtureStore.StreamQuery
            public mutating func next() async throws -> Result? {
                guard let samples = await query.next() else { return nil }
                return Result(addedSamples: samples as! [Sample])
            }
        }

        public func makeAsyncIterator() -> Iterator {
            Iterator(query: SourceFixtureStore.shared.openStreamQuery(predicate: predicate))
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
