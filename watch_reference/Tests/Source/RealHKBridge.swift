import Foundation
import HealthKit

// Pure in-memory probe against Apple's real macOS HealthKit.framework.
// Instantiates no HKHealthStore and performs no HealthKit authorization or queries.
// Verifies HKMetadataKeyWasUserEntered Swift/NSNumber bridging (direct and NSSecureCoding
// XPC round-trip) and HKDevice field preservation for English and Chinese metadata.

let type = HKQuantityType(.heartRate)
let quantity = HKQuantity(unit: HKUnit.count().unitDivided(by: .minute()), doubleValue: 72.5)
let stamp = Date(timeIntervalSince1970: 1767323045.125)

let metadataCases: [(String, [String: Any]?)] = [
    ("bool_true", [HKMetadataKeyWasUserEntered: true]),
    ("bool_false", [HKMetadataKeyWasUserEntered: false]),
    ("nsnumber_true", [HKMetadataKeyWasUserEntered: NSNumber(value: true)]),
    ("nsnumber_1", [HKMetadataKeyWasUserEntered: NSNumber(value: 1)]),
    ("nsnumber_0", [HKMetadataKeyWasUserEntered: NSNumber(value: 0)]),
    ("nsnumber_2", [HKMetadataKeyWasUserEntered: NSNumber(value: 2)]),
    ("swift_int_1", [HKMetadataKeyWasUserEntered: 1]),
    ("swift_int_0", [HKMetadataKeyWasUserEntered: 0]),
    ("absent", nil),
]

var bridging: [[String: Any]] = []
for (name, meta) in metadataCases {
    let direct = HKQuantitySample(
        type: type, quantity: quantity, start: stamp, end: stamp, device: nil, metadata: meta
    )
    let archived = try! NSKeyedArchiver.archivedData(withRootObject: direct, requiringSecureCoding: true)
    let unarchived = try! NSKeyedUnarchiver.unarchivedObject(
        ofClass: HKQuantitySample.self, from: archived
    )!

    func inspect(_ sample: HKQuantitySample) -> [String: Any] {
        let raw = sample.metadata?[HKMetadataKeyWasUserEntered]
        return [
            "as_bool_true": (raw as? Bool) == true,
            "as_nsnumber_bool_true": (raw as? NSNumber)?.boolValue == true,
        ]
    }

    bridging.append([
        "case": name,
        "direct": inspect(direct),
        "xpc_roundtrip": inspect(unarchived),
    ])
}

let zhWatchDevice = HKDevice(
    name: "张伟的 Apple Watch",
    manufacturer: "Apple Inc.",
    model: "Watch",
    hardwareVersion: "Watch7,5",
    firmwareVersion: nil,
    softwareVersion: "11.1",
    localIdentifier: nil,
    udiDeviceIdentifier: nil
)
let zhBleDevice = HKDevice(
    name: "迈金心率臂带",
    manufacturer: "Magene",
    model: "H603",
    hardwareVersion: "1.2",
    firmwareVersion: nil,
    softwareVersion: nil,
    localIdentifier: "CB-UUID-0002",
    udiDeviceIdentifier: nil
)

let watchSample = HKQuantitySample(
    type: type,
    quantity: quantity,
    start: stamp,
    end: stamp,
    device: zhWatchDevice,
    metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.wrist.rawValue)]
)
let bleSample = HKQuantitySample(
    type: type,
    quantity: quantity,
    start: stamp,
    end: stamp,
    device: zhBleDevice,
    metadata: [HKMetadataKeyHeartRateSensorLocation: NSNumber(value: HKHeartRateSensorLocation.chest.rawValue)]
)

let local = HKDevice.local()

let result: [String: Any] = [
    "bridging": bridging,
    "watch_device": [
        "name": watchSample.device?.name ?? "",
        "manufacturer": watchSample.device?.manufacturer ?? "",
        "model": watchSample.device?.model ?? "",
        "hardware_version": watchSample.device?.hardwareVersion ?? "",
        "sensor_location": (watchSample.metadata?[HKMetadataKeyHeartRateSensorLocation] as? NSNumber)?.intValue ?? -1,
    ],
    "ble_device": [
        "name": bleSample.device?.name ?? "",
        "manufacturer": bleSample.device?.manufacturer ?? "",
        "model": bleSample.device?.model ?? "",
        "hardware_version": bleSample.device?.hardwareVersion ?? "",
        "local_identifier": bleSample.device?.localIdentifier ?? "",
        "sensor_location": (bleSample.metadata?[HKMetadataKeyHeartRateSensorLocation] as? NSNumber)?.intValue ?? -1,
    ],
    "local_device_manufacturer": local.manufacturer ?? "",
    "local_device_has_model": !(local.model ?? "").isEmpty,
    "local_device_has_hardware_version": !(local.hardwareVersion ?? "").isEmpty,
]

let json = try! JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
print(String(decoding: json, as: UTF8.self))
