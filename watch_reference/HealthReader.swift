import HealthKit

enum HealthReader {
    static func load(_ interval: DateInterval) async throws -> Preview {
        let store = HKHealthStore()
        let type = HKQuantityType(.heartRate)
        try await store.requestAuthorization(toShare: [], read: [type])
        let dates = HKQuery.predicateForSamples(
            withStart: interval.start, end: interval.end, options: .strictStartDate
        )
        let query = HKSampleQueryDescriptor(
            predicates: [.quantitySample(type: type, predicate: dates)],
            sortDescriptors: [SortDescriptor(\.startDate)]
        )
        let samples = try await query.result(for: store)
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
