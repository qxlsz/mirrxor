import CoreTransferable
import Foundation
import HealthKit
import UniformTypeIdentifiers

// Synthetic CSV preview and sharing lifecycle driver, one JSON command per line.
// Built for Mac Catalyst by Tests/csv_checks.py against Tests/CSV/HealthKit.swift.
// Never opens a share sheet, never touches real HealthKit or devices, and audits
// FileManager.default.temporaryDirectory for zero app-written temporary files.

#if LEGACY_BASELINE
// Exact reproduction of commit 1b9a41d WatchReference.swift CSVFile + ReferenceView state
// (verified against source/WatchReference.swift by Tests/csv_checks.py), invoking the real
// unmodified 1b9a41d HealthReader.load(_:) and Preview.
struct CSVFile: Transferable {
    let data: Data

    static var transferRepresentation: some TransferRepresentation {
        DataRepresentation(exportedContentType: .commaSeparatedText) { file in
            file.data
        }
        .suggestedFileName("watch-reference.csv")
    }
}

@MainActor
final class PreviewSession {
    private(set) var minutes = 5
    private(set) var loading = false
    private(set) var failed = false
    private(set) var preview: Preview?
    private(set) var relayActive = false

    var shareFile: CSVFile? {
        guard let data = preview?.csv else { return nil }
        return CSVFile(data: data)
    }

    func selectMinutes(_ value: Int) {
        minutes = value
        preview = nil
        failed = false
    }

    func read(now: Date = Date()) {
        load(DateInterval(start: now.addingTimeInterval(-60 * Double(minutes)), end: now))
    }

    func load(_ interval: DateInterval) {
        loading = true
        failed = false
        preview = nil
        Task {
            defer { loading = false }
            do {
                preview = try await HealthReader.load(interval)
            } catch {
                failed = true
            }
        }
    }

    func retry() {
        guard let interval = preview?.interval else { return }
        load(interval)
    }

    // 1b9a41d has no stop/cancel control during loading.
    func stop() {}

    // 1b9a41d Clear preview only sets preview = nil.
    func clear() {
        preview = nil
    }

    // 1b9a41d .onChange(of: phase) == .background only clears link and stops relay.
    func handleBackground() {}

    // 1b9a41d starting relay does not touch preview or in-flight fetch.
    func setRelayActive(_ active: Bool) {
        relayActive = active
    }
}
#endif

@MainActor
enum CSVHarness {
    static var session = PreviewSession()
    static var handles: [String: CSVFile] = [:]
    static var handleCounter = 0
    static var directTasks: [Int: Task<String, Never>] = [:]
    static var directTaskCounter = 0
    static var directResults: [Int: [String: Any]] = [:]

    struct SampleSpec: Decodable {
        let offset: Double?
        let epoch: Double?
        let bpm: String
        let bundle: String?
        let product: String?
        let product_nil: Bool?
        let manual: Bool?
        let device_nil: Bool?
        let device_manufacturer: String?
        let device_model: String?
        let device_hardware: String?
        let sensor_location: Int?
    }

    static func makeSample(_ spec: SampleSpec, base: Date = Date()) -> HKQuantitySample {
        let date: Date
        if let epoch = spec.epoch {
            date = Date(timeIntervalSince1970: epoch)
        } else {
            date = base.addingTimeInterval(spec.offset ?? 0)
        }
        let bpm: Double
        switch spec.bpm.lowercased() {
        case "nan": bpm = .nan
        case "inf", "+inf", "infinity": bpm = .infinity
        case "-inf", "-infinity": bpm = -.infinity
        default: bpm = Double(spec.bpm)!
        }
        let product: String? = (spec.product_nil == true) ? nil : (spec.product ?? "Watch7,1")
        let explicitDevice: HKDevice?
        if spec.device_manufacturer != nil || spec.device_model != nil || spec.device_hardware != nil {
            explicitDevice = HKDevice(
                name: nil,
                manufacturer: spec.device_manufacturer,
                model: spec.device_model,
                hardwareVersion: spec.device_hardware
            )
        } else {
            explicitDevice = nil
        }
        return HKQuantitySample(
            startDate: date,
            bpm: bpm,
            bundle: spec.bundle ?? "com.apple.health.synthetic",
            product: product,
            manual: spec.manual ?? false,
            device: explicitDevice,
            explicitNilDevice: spec.device_nil == true,
            sensorLocation: spec.sensor_location
        )
    }

    static func decodeSamples(_ rawObj: Any, base: Date = Date()) -> [HKQuantitySample] {
        let raw = try! JSONSerialization.data(withJSONObject: rawObj)
        let specs = try! JSONDecoder().decode([SampleSpec].self, from: raw)
        return specs.map { makeSample($0, base: base) }
    }

    static let initialSysTemp: Set<String> = {
        let dir = FileManager.default.temporaryDirectory
        return Set((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [])
    }()

    static func tempFiles() -> [String] {
        var found: [String] = []
        if let custom = ProcessInfo.processInfo.environment["CSV_AUDIT_TMPDIR"], !custom.isEmpty {
            let items = (try? FileManager.default.contentsOfDirectory(atPath: custom)) ?? []
            found.append(contentsOf: items.map { "tmp:\($0)" })
        }
        let sysDir = FileManager.default.temporaryDirectory
        let currentSys = Set((try? FileManager.default.contentsOfDirectory(atPath: sysDir.path)) ?? [])
        for name in currentSys.subtracting(initialSysTemp) {
            if name.lowercased().contains("watch") || name.lowercased().contains("csv") {
                found.append("sys:\(name)")
            }
        }
        return found.sorted()
    }

    static func exportCSVFile(_ file: CSVFile) async -> [String: Any] {
        if #available(iOS 18.2, macCatalyst 18.2, *) {
            do {
                let data = try await file.exported(as: .commaSeparatedText)
                return [
                    "ok": true,
                    "bytes": data.count,
                    "text": String(decoding: data, as: UTF8.self),
                ]
            } catch is CancellationError {
                return ["ok": false, "cancelled": true, "error": "CancellationError"]
            } catch {
                return ["ok": false, "cancelled": false, "error": String(describing: error)]
            }
        } else {
            return ["ok": false, "cancelled": false, "error": "CoreTransferable exported(as:) unavailable"]
        }
    }

    static func state() -> [String: Any] {
        var answer: [String: Any] = [
            "minutes": session.minutes,
            "loading": session.loading,
            "failed": session.failed,
            "has_preview": session.preview != nil,
            "has_share": session.shareFile != nil,
            "health": FakeCSVHealthController.shared.snapshot(),
            "temp_files": tempFiles(),
        ]
        if let p = session.preview {
            var reasonCounts: [String: Int] = [:]
            for entry in p.exclusions.entries {
                reasonCounts[entry.reason.rawValue] = entry.count
            }
            answer["preview"] = [
                "start": p.interval.start.timeIntervalSince1970,
                "end": p.interval.end.timeIntervalSince1970,
                "duration": p.interval.duration,
                "rows": p.rows,
                "unknown": p.unknown,
                "excluded": p.excluded,
                "exclusions": [
                    "excluded": p.exclusions.excluded,
                    "unknown": p.exclusions.unknown,
                    "total": p.exclusions.total,
                    "counts": reasonCounts,
                    "lines": p.exclusions.lines,
                ],
                "longest_gap": p.longestGap,
                "csv": (p.csv.map { String(decoding: $0, as: UTF8.self) } as Any?) ?? NSNull(),
            ]
        }
        return answer
    }

    static func settle(_ ms: Int = 25) async {
        try? await Task.sleep(for: .milliseconds(ms))
    }

    static func handle(_ cmd: [String: Any]) async -> [String: Any] {
        let op = cmd["op"] as! String
        var extra: [String: Any] = [:]

        switch op {
        case "reset":
            session = PreviewSession()
            handles.removeAll()
            handleCounter = 0
            for t in directTasks.values { t.cancel() }
            directTasks.removeAll()
            directResults.removeAll()
            FakeCSVHealthController.shared.reset()
        case "config":
            FakeCSVHealthController.shared.configure(
                holdAuth: cmd["hold_auth"] as? Bool,
                holdQuery: cmd["hold_query"] as? Bool,
                cooperativeCancel: cmd["cooperative"] as? Bool
            )
            if let avail = cmd["available"] as? Bool {
                FakeCSVHealthController.shared.setAvailable(avail)
            }
            if let rawSamples = cmd["default_samples"] {
                let base = (cmd["base_epoch"] as? Double).map { Date(timeIntervalSince1970: $0) } ?? Date()
                FakeCSVHealthController.shared.setDefaultSamples(decodeSamples(rawSamples, base: base))
            }
        case "select_minutes":
            session.selectMinutes(cmd["minutes"] as! Int)
            await settle((cmd["wait_ms"] as? Int) ?? 15)
        case "read":
            let now = (cmd["now_epoch"] as? Double).map { Date(timeIntervalSince1970: $0) } ?? Date()
            session.read(now: now)
            if (cmd["yield"] as? Bool) ?? true {
                await settle((cmd["wait_ms"] as? Int) ?? 25)
            }
        case "load_interval":
            let start = Date(timeIntervalSince1970: cmd["start_epoch"] as! Double)
            let end = Date(timeIntervalSince1970: cmd["end_epoch"] as! Double)
            session.load(DateInterval(start: start, end: end))
            if (cmd["yield"] as? Bool) ?? true {
                await settle((cmd["wait_ms"] as? Int) ?? 25)
            }
        case "read_and_stop":
            // Synchronously stop in the same MainActor turn before the spawned Task starts.
            let now = (cmd["now_epoch"] as? Double).map { Date(timeIntervalSince1970: $0) } ?? Date()
            session.read(now: now)
            session.stop()
            await settle((cmd["wait_ms"] as? Int) ?? 40)
        case "read_and_background":
            let now = (cmd["now_epoch"] as? Double).map { Date(timeIntervalSince1970: $0) } ?? Date()
            session.read(now: now)
            session.handleBackground()
            await settle((cmd["wait_ms"] as? Int) ?? 40)
        case "read_and_change_minutes":
            let now = (cmd["now_epoch"] as? Double).map { Date(timeIntervalSince1970: $0) } ?? Date()
            session.read(now: now)
            session.selectMinutes(cmd["minutes"] as! Int)
            await settle((cmd["wait_ms"] as? Int) ?? 40)
        case "retry":
            session.retry()
            if (cmd["yield"] as? Bool) ?? true {
                await settle((cmd["wait_ms"] as? Int) ?? 25)
            }
        case "stop":
            session.stop()
            await settle((cmd["wait_ms"] as? Int) ?? 25)
        case "clear":
            session.clear()
            await settle((cmd["wait_ms"] as? Int) ?? 15)
        case "background":
            session.handleBackground()
            await settle((cmd["wait_ms"] as? Int) ?? 25)
        case "relay_active":
            session.setRelayActive(cmd["active"] as! Bool)
            await settle((cmd["wait_ms"] as? Int) ?? 15)
        case "resolve_auth":
            let ok = (cmd["ok"] as? Bool) ?? true
            let code = (cmd["error_code"] as? String) ?? "errorAuthorizationDenied"
            extra["resolved"] = FakeCSVHealthController.shared.resolveAuth(
                cmd["id"] as! Int, ok: ok, errorCode: code
            )
            await settle((cmd["wait_ms"] as? Int) ?? 30)
        case "resolve_query":
            let base = (cmd["base_epoch"] as? Double).map { Date(timeIntervalSince1970: $0) } ?? Date()
            let samples = decodeSamples(cmd["samples"]!, base: base)
            extra["resolved"] = FakeCSVHealthController.shared.resolveQuery(cmd["id"] as! Int, samples: samples)
            await settle((cmd["wait_ms"] as? Int) ?? 30)
        case "fail_query":
            let code = (cmd["error_code"] as? String) ?? "errorDatabaseInaccessible"
            extra["resolved"] = FakeCSVHealthController.shared.failQuery(cmd["id"] as! Int, errorCode: code)
            await settle((cmd["wait_ms"] as? Int) ?? 30)
        case "capture_share":
            if let file = session.shareFile {
                handleCounter += 1
                let key = "h\(handleCounter)"
                handles[key] = file
                extra["handle"] = key
            } else {
                extra["handle"] = NSNull()
            }
        case "export_handle":
            let key = cmd["handle"] as! String
            if let file = handles[key] {
                extra["export"] = await exportCSVFile(file)
            } else {
                extra["export"] = ["ok": false, "error": "unknown handle"]
            }
        case "dealloc_export_check":
            // Verify a CSVFile does not retain raw CSV bytes or export after its PreviewSession deallocates.
            let start = Date(timeIntervalSince1970: cmd["start_epoch"] as! Double)
            let end = Date(timeIntervalSince1970: cmd["end_epoch"] as! Double)
            let samples = decodeSamples(cmd["samples"]!, base: start)
            FakeCSVHealthController.shared.configure(holdAuth: false, holdQuery: false)
            FakeCSVHealthController.shared.setDefaultSamples(samples)
            var captured: CSVFile?
            do {
                let tempSession = PreviewSession()
                tempSession.load(DateInterval(start: start, end: end))
                let deadline = Date().addingTimeInterval(2.0)
                while tempSession.loading && Date() < deadline {
                    await settle(5)
                }
                captured = tempSession.shareFile
                if let captured {
                    extra["before_dealloc"] = await exportCSVFile(captured)
                }
            }
            if let captured {
                extra["after_dealloc"] = await exportCSVFile(captured)
            }
        case "direct_start":
            // Call HealthReader.load(_:) directly inside a controlled Task (no PreviewSession).
            let start = Date(timeIntervalSince1970: cmd["start_epoch"] as! Double)
            let end = Date(timeIntervalSince1970: cmd["end_epoch"] as! Double)
            let cancelImmediately = (cmd["cancel_immediately"] as? Bool) ?? false
            directTaskCounter += 1
            let tid = directTaskCounter
            let task = Task<String, Never> {
                do {
                    let preview = try await HealthReader.load(DateInterval(start: start, end: end))
                    var reasonCounts: [String: Int] = [:]
                    for entry in preview.exclusions.entries {
                        reasonCounts[entry.reason.rawValue] = entry.count
                    }
                    directResults[tid] = [
                        "outcome": "ok",
                        "rows": preview.rows,
                        "unknown": preview.unknown,
                        "excluded": preview.excluded,
                        "exclusions": [
                            "excluded": preview.exclusions.excluded,
                            "unknown": preview.exclusions.unknown,
                            "total": preview.exclusions.total,
                            "counts": reasonCounts,
                            "lines": preview.exclusions.lines,
                        ],
                        "longest_gap": preview.longestGap,
                        "csv": (preview.csv.map { String(decoding: $0, as: UTF8.self) } as Any?) ?? NSNull(),
                    ]
                    return "ok"
                } catch is CancellationError {
                    directResults[tid] = ["outcome": "cancelled"]
                    return "cancelled"
                } catch {
                    directResults[tid] = ["outcome": "error", "error": String(describing: error)]
                    return "error"
                }
            }
            directTasks[tid] = task
            if cancelImmediately { task.cancel() }
            await settle((cmd["wait_ms"] as? Int) ?? 30)
            extra["task_id"] = tid
            if let res = directResults[tid] { extra["result"] = res }
        case "direct_cancel":
            let tid = cmd["task_id"] as! Int
            directTasks[tid]?.cancel()
            await settle((cmd["wait_ms"] as? Int) ?? 30)
            if let res = directResults[tid] { extra["result"] = res }
        case "direct_status":
            let tid = cmd["task_id"] as! Int
            await settle((cmd["wait_ms"] as? Int) ?? 20)
            if let res = directResults[tid] { extra["result"] = res }
        case "state":
            break
        default:
            extra["error"] = "unknown op: \(op)"
        }

        var out = state()
        for (k, v) in extra { out[k] = v }
        return out
    }
}

Thread.detachNewThread {
    while let line = readLine() {
        let done = DispatchSemaphore(value: 0)
        Task { @MainActor in
            let obj = try! JSONSerialization.jsonObject(with: Data(line.utf8)) as! [String: Any]
            let answer = await CSVHarness.handle(obj)
            print(String(decoding: try! JSONSerialization.data(withJSONObject: answer), as: UTF8.self))
            fflush(stdout)
            done.signal()
        }
        done.wait()
    }
    exit(0)
}
dispatchMain()
