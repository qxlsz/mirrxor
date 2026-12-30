import Combine
import CoreTransferable
import HealthKit
import UniformTypeIdentifiers

enum HealthReaderError: Error {
    case unavailable
}

enum HealthReader {
    static func load(_ interval: DateInterval) async throws -> Preview {
        try Task.checkCancellation()
        guard HKHealthStore.isHealthDataAvailable() else {
            throw HealthReaderError.unavailable
        }
        let store = HKHealthStore()
        let type = HKQuantityType(.heartRate)
        try await store.requestAuthorization(toShare: [], read: [type])
        try Task.checkCancellation()
        let dates = HKQuery.predicateForSamples(
            withStart: interval.start, end: interval.end, options: .strictStartDate
        )
        let query = HKSampleQueryDescriptor(
            predicates: [.quantitySample(type: type, predicate: dates)],
            sortDescriptors: [SortDescriptor(\.startDate)]
        )
        let samples = try await query.result(for: store)
        try Task.checkCancellation()
        return Preview(interval: interval, readings: samples.map(reading))
    }

    static func reading(_ sample: HKQuantitySample) -> Reading {
        let unit = HKUnit.count().unitDivided(by: .minute())
        let rawManual = sample.metadata?[HKMetadataKeyWasUserEntered]
        let manual = (rawManual as? NSNumber)?.boolValue ?? (rawManual as? Bool) ?? false
        let device = sample.device.map {
            Reading.Device(
                manufacturer: $0.manufacturer,
                model: $0.model,
                hardware: $0.hardwareVersion
            )
        }
        let sensorLocation = (sample.metadata?[HKMetadataKeyHeartRateSensorLocation] as? NSNumber)?.intValue
        return Reading(
            start: sample.startDate,
            bpm: sample.quantity.doubleValue(for: unit),
            bundle: sample.sourceRevision.source.bundleIdentifier,
            product: sample.sourceRevision.productType,
            manual: manual,
            device: device,
            sensorLocation: sensorLocation
        )
    }
}

// Revocable in-memory CSV export handle. Holds no CSV bytes and writes no temporary files.
struct CSVFile: Transferable {
    let id: UUID
    private let provider: @Sendable (UUID) async throws -> Data

    init(id: UUID, provider: @escaping @Sendable (UUID) async throws -> Data) {
        self.id = id
        self.provider = provider
    }

    static var transferRepresentation: some TransferRepresentation {
        DataRepresentation(exportedContentType: .commaSeparatedText) { file in
            try await file.provider(file.id)
        }
        .suggestedFileName("watch-reference.csv")
    }
}

@MainActor
final class PreviewSession: ObservableObject {
    @Published private(set) var minutes = 5
    @Published private(set) var loading = false
    @Published private(set) var failed = false
    @Published private(set) var preview: Preview?
    @Published private(set) var shareFile: CSVFile?
    private var relayActive = false
    private var task: Task<Void, Never>?
    private var activeRequestID: UUID?
    private var activePreviewID: UUID?

    deinit {
        task?.cancel()
    }

    func selectMinutes(_ value: Int) {
        guard value != minutes else { return }
        minutes = value
        clear()
    }

    func read(now: Date = Date()) {
        load(DateInterval(start: now.addingTimeInterval(-60 * Double(minutes)), end: now))
    }

    func retry() {
        guard let interval = preview?.interval else { return }
        load(interval)
    }

    func stop() {
        clear()
    }

    func clear() {
        task?.cancel()
        task = nil
        activeRequestID = nil
        activePreviewID = nil
        loading = false
        failed = false
        preview = nil
        shareFile = nil
    }

    func handleBackground() {
        clear()
    }

    func setRelayActive(_ active: Bool) {
        relayActive = active
        if active { clear() }
    }

    func load(_ interval: DateInterval) {
        clear()
        guard !relayActive else { return }
        guard HKHealthStore.isHealthDataAvailable() else {
            failed = true
            return
        }
        let requestID = UUID()
        activeRequestID = requestID
        loading = true
        task = Task { [weak self] in
            guard !Task.isCancelled, self?.activeRequestID == requestID else { return }
            do {
                let loaded = try await HealthReader.load(interval)
                guard let self, !Task.isCancelled, self.activeRequestID == requestID else { return }
                self.finish(requestID: requestID, preview: loaded)
            } catch is CancellationError {
                guard let self, self.activeRequestID == requestID else { return }
                self.activeRequestID = nil
                self.task = nil
                self.loading = false
            } catch {
                guard let self, !Task.isCancelled, self.activeRequestID == requestID else { return }
                self.activeRequestID = nil
                self.task = nil
                self.loading = false
                self.failed = true
            }
        }
    }

    func exportCSV(for id: UUID) throws -> Data {
        guard id == activePreviewID, !loading, !relayActive, let data = preview?.csv else {
            throw CancellationError()
        }
        return data
    }

    private func finish(requestID: UUID, preview loaded: Preview) {
        guard activeRequestID == requestID else { return }
        activeRequestID = nil
        task = nil
        loading = false
        failed = false
        preview = loaded
        if loaded.csv != nil {
            let token = UUID()
            activePreviewID = token
            shareFile = CSVFile(id: token) { [weak self] id in
                guard let self else { throw CancellationError() }
                return try await self.exportCSV(for: id)
            }
        } else {
            activePreviewID = nil
            shareFile = nil
        }
    }
}
