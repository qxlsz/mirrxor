#!/usr/bin/env python3
"""One-command offline rehearsal of Pulse v3 + multi-LAN (63ec546 atop db59867) × WatchReference.

Exercises synthetic fixtures, unmodified WatchReference Swift encoding, three-way
source attribution, CSV cancellation/revocation, fast refusal/expired-link recovery,
and the Pulse v3 + multi-LAN Mac receiver, session matcher, and dashboard logic
extracted from local Git objects into an isolated temporary directory over loopback
(127.0.0.1) and injected sockets only.

Makes no network requests outside 127.0.0.1, opens no cameras, touches no participant
files or real keys, and modifies no repository files.

Exit codes:
  0  All pairing, multi-LAN, provenance, cancellation, and recovery checks passed.
  1  One or more contract checks failed (contract defect, schema mismatch, or drift).
  2  Host prerequisite missing (cryptography>=42, swiftc, or git ref unavailable).
"""

import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import platform
import re
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.parse

DEFAULT_MAC_REF = "db59867"
DEFAULT_MAC_LAN_REF = "63ec546"

MAC_BASE_FILES = (
    "__init__.py",
    "session.py",
    "charts.py",
    "camera_status.py",
    "preflight.py",
    "app.py",
)
MAC_LAN_FILES = (
    "lan.py",
    "lan_ui.py",
    "watch_relay.py",
)
MAC_ALL_FILES = (*MAC_BASE_FILES, *MAC_LAN_FILES)

SWIFT_PHONE_FILES = (
    "Reference.swift",
    "HealthReader.swift",
    "Relay.swift",
    "WorkoutWire.swift",
    "PhoneBridge.swift",
    "WebRelay.swift",
)
WATCH_EXTRACT_FILES = (*SWIFT_PHONE_FILES, "Pairing.swift", "watch_relay.py")

DIAGNOSTICS_GUIDE = [
    {
        "id": "multi_lan_binding",
        "symptom": "Mac shows 'Multiple private LANs found...' or 'No private LAN available. Use manual entry or CSV.'",
        "cause": "Pulse v3 + multi-LAN (63ec546) accepts Wi-Fi and USB Ethernet (en3+) RFC1918 IPv4 interfaces, excludes VPN/bridge/link-local/CGNAT/iPhone-USB/Bluetooth-PAN/bare-Thunderbolt, and requires explicit user selection when more than one private LAN is active.",
        "action": "Choose the exact Wi-Fi or USB Ethernet interface shared with your iPhone in the Private network dialog, or use post-stop Watch Reference Share CSV -> Mac Import CSV.",
    },
    {
        "id": "invalid_pairing_uri",
        "symptom": "iPhone shows 'Paste a fresh pairing link from a Mac on a private IPv4 network.'",
        "cause": "Link was truncated, uppercased, non-private IP, hostname, port 0/invalid, or had trailing slash/query.",
        "action": "Copy the full lowercase watchref://<private-ipv4>:<port>/<64-hex-pin>/<32-hex-token> string via Universal Clipboard and paste within 2 minutes; overwrite clipboard afterward.",
    },
    {
        "id": "wrong_tls_pin",
        "symptom": "iPhone immediately shows 'Pairing link no longer matches the Mac certificate. Generate a fresh link on your Mac and pair again.'",
        "cause": "Leaf certificate SHA-256 pin mismatch (stale link from a prior Mac Link iPhone session, or wrong host). Bearer token is never sent.",
        "action": "End any old link on Mac, click Link iPhone to generate a fresh ephemeral cert+pin, copy via Universal Clipboard, and paste within 2 minutes.",
    },
    {
        "id": "wrong_bearer_token",
        "symptom": "iPhone immediately shows 'Pairing link expired or was rejected by the Mac. Generate a fresh link on your Mac and pair again.'",
        "cause": "TLS pin matched, but the 32-hex bearer token was altered/truncated or the single-use listener expired mid-handshake.",
        "action": "Generate a fresh link on Mac and copy the complete string without edits.",
    },
    {
        "id": "expired_refused_reused_recovery",
        "symptom": "iPhone immediately shows 'This pairing link was already used...' or 'Mac refused the connection... Generate a fresh link on your Mac and pair again.'",
        "cause": "Single-use link was already authenticated locally (detected via in-memory SHA-256 digest), already consumed on Mac, expired (>120 s), or the Mac receiver stopped. Relay fails fast on ECONNREFUSED instead of stalling 20 s.",
        "action": "Generate a brand-new link on Mac via Link iPhone and pair once; never reuse an earlier link.",
    },
    {
        "id": "source_provenance",
        "symptom": "Desk or CSV shows 'Not sent / Not exported: N excluded · M unknown' and skips external-sensor or incomplete readings.",
        "cause": "Three-way conservative source filtering requires non-manual finite (0, 300] BPM with com.apple.health.* source, Watch<m>,<n> productType, matching Apple Watch HKDevice metadata, and non-contradictory sensor location. External BLE chest straps/armbands/earbuds and manual/third-party/Shortcuts entries are excluded; missing HKDevice/product/.other sensor are held out as unknown.",
        "action": "Verify readings originate from Apple Watch wrist HR; keep external sensors separate and review aggregate non-identifying exclusion counts.",
    },
    {
        "id": "clock_skew_future",
        "symptom": "Mac shows 'Future Watch sample skipped. Check device clocks.' and Watch stays 'Waiting for measurement'.",
        "cause": "Watch/iPhone UTC clock is ahead of the Mac clock.",
        "action": "Enable Set Automatically (NTP) on Mac, iPhone, and Apple Watch, then start a fresh session.",
    },
    {
        "id": "stale_watch_display",
        "symptom": "Mac Watch line shows 'Connected · Stale · N s ago' or note says 'Historical pair · Provisional' / 'Delayed sample skipped'.",
        "cause": "Sample is >15 s old (normal for sparse Desk Health sync). Pulse v3 separates connection state from sample freshness and keeps all timestamp pairs provisional.",
        "action": "Keep iPhone unlocked for Desk sync, use Share CSV -> Import CSV after Stop for delayed readings, or use Watch workout mode only during an actual indoor walk.",
    },
    {
        "id": "no_provisional_match",
        "symptom": "Watch sample arrives ('Connected · Latest sample') but History shows 'No matched reference'.",
        "cause": "Camera is still in its 20 s warmup, camera abstained/froze/stalled on that window, or sample did not fall within 1.6 s before an accepted window end.",
        "action": "Wait for an accepted 20 s camera window (steady light, one face centered, non-frozen camera), or import delayed Watch CSV after Stop.",
    },
    {
        "id": "csv_cancellation",
        "symptom": "Share CSV is unavailable or cancels after Stop reading, Clear preview, backgrounding, interval change, or live relay start.",
        "cause": "PreviewSession cancels in-flight HealthKit reads, clears in-memory previews and aggregate exclusion counts, and revokes the in-memory CoreTransferable CSVFile handle without writing temporary CSV files.",
        "action": "Tap Read heart rate from Health again in the foreground while live relay is inactive.",
    },
    {
        "id": "desk_cancellation",
        "symptom": "Desk session stops immediately on Stop, backgrounding, or past the 20 s heartbeat timeout.",
        "cause": "Relay.swift enforces Task.isCancelled before auth/query, connection identity checks, forceCancel() on stop, and in-loop <20 s heartbeat checks.",
        "action": "Generate a fresh pairing link on Mac to start a new foreground desk session.",
    },
]

CONTRACT_SWIFT_MAIN = r"""
import Foundation
import Network

struct PairingProbe: Decodable {
    let label: String
    let uri: String
    let expectValid: Bool
}

struct PairingResult: Encodable {
    let label: String
    let uri: String
    let expectValid: Bool
    let accepted: Bool
    let host: String?
    let port: UInt16?
    let pinLen: Int?
    let tokenLen: Int?
}

struct DeviceSpec: Decodable {
    let manufacturer: String?
    let model: String?
    let hardware: String?
}

struct ReadingSpec: Decodable {
    let label: String
    let epoch: Double
    let bpm: Double?
    let bpmSpecial: String?
    let bundle: String
    let product: String?
    let manual: Bool
    let device: DeviceSpec?
    let sensorLocation: Int?
}

struct ReadingCheckRequest: Decodable {
    let intervalStart: Double
    let intervalDuration: Double
    let readings: [ReadingSpec]
}

struct ReadingResult: Encodable {
    let label: String
    let valid: Bool
    let isWatch: Bool
    let verdictKind: String
    let verdictReason: String?
    let frame: String?
}

struct ReadingCheckResponse: Encodable {
    let readings: [ReadingResult]
    let rows: [String]
    let unknown: Int
    let excluded: Int
    let exclusionLines: [String]
    let longestGap: Double
    let csv: String?
}

struct SendFrameItem: Decodable {
    let epoch: Double?
    let bpm: Double?
    let bundle: String?
    let product: String?
    let manual: Bool?
    let device: DeviceSpec?
    let sensorLocation: Int?
    let raw: String?
}

struct SendRequest: Decodable {
    let port: UInt16
    let pin: String
    let token: String
    let frames: [SendFrameItem]
    let sendPing: Bool
}

struct SendResponse: Encodable {
    let tlsReady: Bool
    let authOk: Bool
    let pongOk: Bool
    let framesSent: Int
    let wireFrames: [String]
    let errorState: String?
}

func resolveBpm(_ bpm: Double?, _ special: String?) -> Double {
    switch special {
    case "nan": return .nan
    case "inf": return .infinity
    case "-inf": return -.infinity
    default: return bpm ?? 0
    }
}

func defaultWatchDevice(_ product: String?) -> Reading.Device {
    Reading.Device(manufacturer: "Apple Inc.", model: "Watch", hardware: product ?? "Watch7,1")
}

func toReadingDevice(_ spec: DeviceSpec?) -> Reading.Device? {
    guard let spec else { return nil }
    return Reading.Device(manufacturer: spec.manufacturer, model: spec.model, hardware: spec.hardware)
}

func verdictInfo(_ verdict: SourceVerdict) -> (String, String?) {
    switch verdict {
    case .eligible: return ("eligible", nil)
    case .unknown(let reason): return ("unknown", reason.rawValue)
    case .excluded(let reason): return ("excluded", reason.rawValue)
    }
}

func emit<T: Encodable>(_ value: T) {
    let data = try! JSONEncoder().encode(value)
    print(String(decoding: data, as: UTF8.self))
    fflush(stdout)
}

let args = CommandLine.arguments

if args.contains("--check-pairing") {
    let stdinData = FileHandle.standardInput.readDataToEndOfFile()
    let probes = try! JSONDecoder().decode([PairingProbe].self, from: stdinData)
    let results = probes.map { probe -> PairingResult in
        if let parsed = Pairing(probe.uri) {
            return PairingResult(
                label: probe.label,
                uri: probe.uri,
                expectValid: probe.expectValid,
                accepted: true,
                host: parsed.host,
                port: parsed.port,
                pinLen: parsed.pin.count,
                tokenLen: parsed.token.count
            )
        }
        return PairingResult(
            label: probe.label,
            uri: probe.uri,
            expectValid: probe.expectValid,
            accepted: false,
            host: nil,
            port: nil,
            pinLen: nil,
            tokenLen: nil
        )
    }
    emit(results)
    exit(0)
}

if args.contains("--check-reading-and-csv") {
    let stdinData = FileHandle.standardInput.readDataToEndOfFile()
    let req = try! JSONDecoder().decode(ReadingCheckRequest.self, from: stdinData)
    var built: [Reading] = []
    var results: [ReadingResult] = []
    for spec in req.readings {
        let r = Reading(
            start: Date(timeIntervalSince1970: spec.epoch),
            bpm: resolveBpm(spec.bpm, spec.bpmSpecial),
            bundle: spec.bundle,
            product: spec.product,
            manual: spec.manual,
            device: toReadingDevice(spec.device),
            sensorLocation: spec.sensorLocation
        )
        built.append(r)
        let (vKind, vReason) = verdictInfo(r.verdict)
        let frameStr = r.frame.map { String(decoding: $0, as: UTF8.self) }
        results.append(ReadingResult(
            label: spec.label,
            valid: r.valid,
            isWatch: r.isWatch,
            verdictKind: vKind,
            verdictReason: vReason,
            frame: frameStr
        ))
    }
    let interval = DateInterval(start: Date(timeIntervalSince1970: req.intervalStart), duration: req.intervalDuration)
    let preview = Preview(interval: interval, readings: built)
    let csvStr = preview.csv.map { String(decoding: $0, as: UTF8.self) }
    emit(ReadingCheckResponse(
        readings: results,
        rows: preview.rows,
        unknown: preview.unknown,
        excluded: preview.excluded,
        exclusionLines: preview.exclusions.lines,
        longestGap: preview.longestGap,
        csv: csvStr
    ))
    exit(0)
}

if args.contains("--send-frames") {
    let stdinData = FileHandle.standardInput.readDataToEndOfFile()
    let req = try! JSONDecoder().decode(SendRequest.self, from: stdinData)
    var encodedFrames: [Data] = []
    var wireStrings: [String] = []
    for item in req.frames {
        if let raw = item.raw {
            encodedFrames.append(Data(raw.utf8))
            wireStrings.append(raw)
        } else {
            let prod = item.product ?? "Watch7,1"
            let dev = item.device.map(toReadingDevice) ?? defaultWatchDevice(prod)
            let r = Reading(
                start: Date(timeIntervalSince1970: item.epoch ?? 0),
                bpm: item.bpm ?? 0,
                bundle: item.bundle ?? "com.apple.health.watch",
                product: prod,
                manual: item.manual ?? false,
                device: dev,
                sensorLocation: item.sensorLocation
            )
            if let f = r.frame {
                encodedFrames.append(f)
                wireStrings.append(String(decoding: f, as: UTF8.self))
            }
        }
    }

    let client = Pairing.connection(host: "127.0.0.1", port: req.port, pin: req.pin)
    var finished = false
    var tlsReady = false
    var authOk = false
    var pongOk = false
    var framesSent = 0

    func finish(_ err: String?) {
        guard !finished else { return }
        finished = true
        client.forceCancel()
        emit(SendResponse(
            tlsReady: tlsReady,
            authOk: authOk,
            pongOk: pongOk,
            framesSent: framesSent,
            wireFrames: wireStrings,
            errorState: err
        ))
        exit(0)
    }

    DispatchQueue.main.asyncAfter(deadline: .now() + 4.0) {
        finish("timeout")
    }

    client.stateUpdateHandler = { state in
        switch state {
        case .ready:
            tlsReady = true
            client.send(content: Data((req.token + "\n").utf8), completion: .contentProcessed { err in
                if let err { finish("send_token_error:\(err)"); return }
            })
            client.receive(minimumIncompleteLength: 3, maximumLength: 3) { data, _, ended, err in
                guard data == Data("OK\n".utf8), !ended, err == nil else {
                    finish("auth_rejected")
                    return
                }
                authOk = true
                var payload = Data()
                for f in encodedFrames { payload.append(f) }
                framesSent = encodedFrames.count
                if req.sendPing {
                    payload.append(Data("PING\n".utf8))
                }
                if payload.isEmpty {
                    finish(nil)
                    return
                }
                client.send(content: payload, completion: .contentProcessed { sendErr in
                    if let sendErr { finish("send_frame_error:\(sendErr)"); return }
                    if req.sendPing {
                        client.receive(minimumIncompleteLength: 5, maximumLength: 5) { pong, _, pEnded, pErr in
                            pongOk = (pong == Data("PONG\n".utf8) && !pEnded && pErr == nil)
                            finish(pongOk ? nil : "pong_failed")
                        }
                    } else {
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) {
                            finish(nil)
                        }
                    }
                })
            }
        case .waiting(.tls(let status)):
            finish("waiting_tls:\(status)")
        case .waiting(.posix(let code)):
            finish("waiting_posix:\(code)")
        case .waiting(let err):
            finish("waiting:\(err)")
        case .failed(.tls(let status)):
            finish("failed_tls:\(status)")
        case .failed(let err):
            finish("failed:\(err)")
        case .cancelled:
            finish("cancelled")
        default:
            break
        }
    }
    client.start(queue: .main)
    dispatchMain()
}

if args.contains("--stream") {
    var conn: NWConnection?
    func sendLine(_ obj: [String: Any]) {
        let data = try! JSONSerialization.data(withJSONObject: obj)
        print(String(decoding: data, as: UTF8.self))
        fflush(stdout)
    }

    Thread.detachNewThread {
        while let line = readLine() {
            let sem = DispatchSemaphore(value: 0)
            let req = (try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any]) ?? [:]
            let cmd = req["cmd"] as? String ?? ""
            DispatchQueue.main.async {
                switch cmd {
                case "connect":
                    let port = UInt16(req["port"] as? Int ?? 0)
                    let pin = req["pin"] as? String ?? ""
                    let token = req["token"] as? String ?? ""
                    let c = Pairing.connection(host: "127.0.0.1", port: port, pin: pin)
                    conn = c
                    var replied = false
                    func done(_ ok: Bool, _ err: String? = nil) {
                        guard !replied else { return }
                        replied = true
                        var out: [String: Any] = ["ok": ok]
                        if let err { out["error"] = err }
                        sendLine(out)
                        sem.signal()
                    }
                    c.stateUpdateHandler = { state in
                        switch state {
                        case .ready:
                            c.send(content: Data((token + "\n").utf8), completion: .contentProcessed { _ in })
                            c.receive(minimumIncompleteLength: 3, maximumLength: 3) { data, _, ended, err in
                                done(data == Data("OK\n".utf8) && !ended && err == nil, err?.localizedDescription)
                            }
                        case .waiting(.tls(let s)): done(false, "waiting_tls:\(s)")
                        case .failed(let e): done(false, "failed:\(e)")
                        case .cancelled: done(false, "cancelled")
                        default: break
                        }
                    }
                    c.start(queue: .main)
                case "send":
                    guard let c = conn else { sendLine(["ok": false, "error": "no_conn"]); sem.signal(); return }
                    let prod = req["product"] as? String ?? "Watch7,1"
                    let r = Reading(
                        start: Date(timeIntervalSince1970: req["epoch"] as? Double ?? 0),
                        bpm: req["bpm"] as? Double ?? 0,
                        bundle: req["bundle"] as? String ?? "com.apple.health.watch",
                        product: prod,
                        manual: req["manual"] as? Bool ?? false,
                        device: defaultWatchDevice(prod),
                        sensorLocation: req["sensor_location"] as? Int
                    )
                    guard let frame = r.frame else {
                        sendLine(["ok": false, "error": "filtered"])
                        sem.signal()
                        return
                    }
                    let frameStr = String(decoding: frame, as: UTF8.self)
                    c.send(content: frame, completion: .contentProcessed { err in
                        sendLine(["ok": err == nil, "frame": frameStr])
                        sem.signal()
                    })
                case "ping":
                    guard let c = conn else { sendLine(["ok": false]); sem.signal(); return }
                    c.send(content: Data("PING\n".utf8), completion: .contentProcessed { err in
                        if err != nil { sendLine(["ok": false]); sem.signal(); return }
                        c.receive(minimumIncompleteLength: 5, maximumLength: 5) { data, _, ended, rErr in
                            sendLine(["ok": data == Data("PONG\n".utf8) && !ended && rErr == nil])
                            sem.signal()
                        }
                    })
                case "close":
                    conn?.forceCancel()
                    conn = nil
                    sendLine(["ok": true])
                    sem.signal()
                default:
                    sendLine(["ok": false, "error": "unknown"])
                    sem.signal()
                }
            }
            sem.wait()
        }
        exit(0)
    }
    dispatchMain()
}

fputs("Unknown command\n", stderr)
exit(2)
"""

RELAY_SWIFT_MAIN = r"""
import Foundation
import WatchConnectivity

// Loopback driver for the real Relay, PhoneBridge, WorkoutGate, and WorkoutMessage.
@MainActor
enum RehearsalPhone {
    static let relay = Relay()
    static let bridge = Mirror(reflecting: relay).children.first { $0.label == "bridge" }!.value as! PhoneBridge
    static let radio = DispatchQueue(label: "rehearsal.radio")
    static var walks: [String: UUID] = [:]
    static var packets: [String: Data] = [:]

    static func make(_ name: String, _ walk: String, _ kind: String, age: Double, bpm: Double?) -> Date {
        let id = walks[walk] ?? UUID()
        walks[walk] = id
        let date = Date().addingTimeInterval(-age)
        packets[name] = WorkoutMessage(id, .init(rawValue: kind)!, at: date, bpm: bpm).encoded!
        return date
    }

    static func send(_ names: [String]) async -> [Int] {
        let batch = names.map { packets[$0]! }, bridge = bridge, radio = radio
        return await withCheckedContinuation { done in
            radio.async {
                var replies = Array(repeating: -1, count: batch.count)
                let group = DispatchGroup()
                for (index, bytes) in batch.enumerated() {
                    group.enter()
                    bridge.session(.default, didReceiveMessageData: bytes) {
                        replies[index] = Int($0[0])
                        group.leave()
                    }
                }
                group.notify(queue: radio) { done.resume(returning: replies) }
            }
        }
    }

    static func handle(_ words: [String]) async -> [String: Any] {
        var answer: [String: Any] = [:]
        switch words[0] {
        case "pair":
            let workout = words.count > 2 ? (words[2] == "workout") : true
            let timeout = words.count > 3 ? Double(words[3])! : 5.0
            let t0 = Date()
            relay.start(words[1], workout: workout)
            let limit = t0.addingTimeInterval(timeout)
            while relay.active,
                  relay.status == "Connecting securely…" || relay.status == "Requesting read access…",
                  Date() < limit {
                try? await Task.sleep(for: .milliseconds(10))
            }
            answer["elapsed_s"] = Date().timeIntervalSince(t0)
        case "make":
            let date = make(words[1], words[2], words[3], age: Double(words[4])!,
                            bpm: words.count > 5 ? Double(words[5]) : nil)
            answer["utc"] = utcTimestamp(date)
            answer["epoch"] = date.timeIntervalSince1970
        case "send":
            answer["replies"] = await send(Array(words.dropFirst()))
        case "stop":
            relay.stop()
        case "tick":
            relay.tick()
        case "wait":
            let ms = Int(Double(words[1])! * 1000)
            try? await Task.sleep(for: .milliseconds(ms))
        default:
            break
        }
        answer["active"] = relay.active
        answer["status"] = relay.status
        answer["sent"] = relay.sent
        answer["skipped"] = relay.skipped
        answer["exclusions"] = [
            "excluded": relay.exclusions.excluded,
            "unknown": relay.exclusions.unknown,
            "total": relay.exclusions.total,
            "lines": relay.exclusions.lines,
        ]
        if let f = relay.lastFailure {
            answer["last_failure"] = f.rawValue
        } else {
            answer["last_failure"] = NSNull()
        }
        if let latest = relay.latest {
            answer["latest_utc"] = utcTimestamp(latest)
        }
        return answer
    }
}

Thread.detachNewThread {
    while let line = readLine() {
        let done = DispatchSemaphore(value: 0)
        Task { @MainActor in
            let cmd = try! JSONDecoder().decode([String].self, from: Data(line.utf8))
            let answer = await RehearsalPhone.handle(cmd)
            print(String(decoding: try! JSONSerialization.data(withJSONObject: answer), as: UTF8.self))
            fflush(stdout)
            done.signal()
        }
        done.wait()
    }
    exit(0)
}
dispatchMain()
"""

SYNTHETIC_HEALTHKIT_SWIFT = r"""
@_exported import Foundation

public let HKMetadataKeyWasUserEntered = "HKWasUserEntered"
public let HKMetadataKeyHeartRateSensorLocation = "HKHeartRateSensorLocation"

public class HKObjectType: NSObject, @unchecked Sendable {}
public class HKSampleType: HKObjectType, @unchecked Sendable {}

public struct HKQuantityTypeIdentifier: Hashable, Sendable {
    public let rawValue: String
    public init(_ rawValue: String) { self.rawValue = rawValue }
    public static let heartRate = HKQuantityTypeIdentifier("HKQuantityTypeIdentifierHeartRate")
}

public final class HKQuantityType: HKSampleType, @unchecked Sendable {
    public let identifier: HKQuantityTypeIdentifier
    public init(_ identifier: HKQuantityTypeIdentifier) {
        self.identifier = identifier
        super.init()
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
        manual: Bool = false,
        manualNumber: NSNumber? = nil,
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
            resolvedDevice = HKDevice(
                name: "Apple Watch",
                manufacturer: "Apple Inc.",
                model: "Watch",
                hardwareVersion: product
            )
        } else {
            resolvedDevice = nil
        }
        var meta: [String: Any] = [:]
        if let manualNumber {
            meta[HKMetadataKeyWasUserEntered] = manualNumber
        } else if manual {
            meta[HKMetadataKeyWasUserEntered] = true
        }
        if let sensorLocation {
            meta[HKMetadataKeyHeartRateSensorLocation] = NSNumber(value: sensorLocation)
        }
        super.init(
            startDate: startDate,
            sourceRevision: HKSourceRevision(bundle: bundle, product: product),
            device: resolvedDevice,
            metadata: meta.isEmpty ? nil : meta
        )
    }
}

public struct HKQueryOptions: OptionSet, Sendable {
    public let rawValue: Int
    public init(rawValue: Int) { self.rawValue = rawValue }
    public static let strictStartDate = HKQueryOptions(rawValue: 1 << 0)
}

public enum HKQuery {
    public static func predicateForSamples(
        withStart startDate: Date?,
        end endDate: Date?,
        options: HKQueryOptions = []
    ) -> NSPredicate {
        NSPredicate(value: true)
    }
}

public struct HKSamplePredicate<SampleType: HKSample>: @unchecked Sendable {
    public static func quantitySample(
        type: HKQuantityType,
        predicate: NSPredicate? = nil
    ) -> HKSamplePredicate<HKQuantitySample> {
        HKSamplePredicate<HKQuantitySample>()
    }
}

public final class HKQueryAnchor: @unchecked Sendable {}

public struct FakeHealthError: Error, Sendable {
    public let message: String
    public init(_ message: String) { self.message = message }
}

public final class FakeHealthController: @unchecked Sendable {
    public static let shared = FakeHealthController()
    private let lock = NSLock()
    private var healthAvailable = true
    private var nextQueryId = 0
    private var authRequests = 0
    private var queryStarts = 0
    private var oneShotCalls = 0
    private var holdOneShot = false
    private var nextOneShotId = 0
    private var oneShotSamples: [HKQuantitySample] = []
    private var pendingOneShots: [Int: CheckedContinuation<[HKQuantitySample], Error>] = [:]
    private var continuations: [Int: AsyncThrowingStream<HKAnchoredObjectQueryDescriptor<HKQuantitySample>.Result, Error>.Continuation] = [:]
    private var stoppedIds: Set<Int> = []

    public func reset() {
        lock.lock()
        let old = Array(continuations.values)
        let oldOneShots = Array(pendingOneShots.values)
        continuations.removeAll()
        pendingOneShots.removeAll()
        stoppedIds.removeAll()
        authRequests = 0
        queryStarts = 0
        oneShotCalls = 0
        holdOneShot = false
        healthAvailable = true
        oneShotSamples = []
        lock.unlock()
        for c in old { c.finish() }
        for c in oldOneShots { c.resume(throwing: CancellationError()) }
    }

    public func setHealthAvailable(_ value: Bool) {
        lock.lock()
        healthAvailable = value
        lock.unlock()
    }

    public func isHealthAvailable() -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return healthAvailable
    }

    public func configureOneShot(hold: Bool, samples: [HKQuantitySample]) {
        lock.lock()
        holdOneShot = hold
        oneShotSamples = samples
        lock.unlock()
    }

    public func recordAuth() {
        lock.lock()
        authRequests += 1
        lock.unlock()
    }

    public func runOneShot() async throws -> [HKQuantitySample] {
        let shouldHold: Bool
        let immediate: [HKQuantitySample]
        lock.lock()
        oneShotCalls += 1
        shouldHold = holdOneShot
        immediate = oneShotSamples
        lock.unlock()
        if !shouldHold { return immediate }
        return try await withCheckedThrowingContinuation { (cont: CheckedContinuation<[HKQuantitySample], Error>) in
            lock.lock()
            nextOneShotId += 1
            pendingOneShots[nextOneShotId] = cont
            lock.unlock()
        }
    }

    public func resolveOneShot(_ id: Int, samples: [HKQuantitySample]? = nil, errorMessage: String? = nil) -> Bool {
        lock.lock()
        let cont = pendingOneShots.removeValue(forKey: id)
        let fallback = oneShotSamples
        lock.unlock()
        guard let cont else { return false }
        if let msg = errorMessage {
            cont.resume(throwing: FakeHealthError(msg))
        } else {
            cont.resume(returning: samples ?? fallback)
        }
        return true
    }

    public func registerQuery(_ cont: AsyncThrowingStream<HKAnchoredObjectQueryDescriptor<HKQuantitySample>.Result, Error>.Continuation) -> Int {
        lock.lock()
        nextQueryId += 1
        let qid = nextQueryId
        queryStarts += 1
        continuations[qid] = cont
        lock.unlock()
        return qid
    }

    public func markStopped(_ qid: Int) {
        lock.lock()
        stoppedIds.insert(qid)
        continuations.removeValue(forKey: qid)
        lock.unlock()
    }

    public func deliver(_ qid: Int, samples: [HKQuantitySample]) -> Bool {
        lock.lock()
        let cont = continuations[qid]
        lock.unlock()
        guard let cont else { return false }
        cont.yield(HKAnchoredObjectQueryDescriptor<HKQuantitySample>.Result(addedSamples: samples))
        return true
    }

    public func snapshot() -> [String: Any] {
        lock.lock()
        defer { lock.unlock() }
        return [
            "auth_requests": authRequests,
            "query_starts": queryStarts,
            "one_shot_calls": oneShotCalls,
            "pending_one_shots": pendingOneShots.keys.sorted(),
            "last_query_id": nextQueryId,
            "stopped_ids": Array(stoppedIds).sorted(),
        ]
    }
}

public final class HKHealthStore: @unchecked Sendable {
    public init() {}
    public static func isHealthDataAvailable() -> Bool { FakeHealthController.shared.isHealthAvailable() }
    public func requestAuthorization(toShare: Set<HKSampleType>, read: Set<HKObjectType>) async throws {
        FakeHealthController.shared.recordAuth()
    }
}

public struct HKSampleQueryDescriptor<Sample: HKSample>: @unchecked Sendable {
    public init(predicates: [HKSamplePredicate<Sample>], sortDescriptors: [SortDescriptor<Sample>]) {}
    public func result(for store: HKHealthStore) async throws -> [Sample] {
        let rows = try await FakeHealthController.shared.runOneShot()
        return rows as! [Sample]
    }
}

public struct HKAnchoredObjectQueryDescriptor<Sample: HKSample>: @unchecked Sendable {
    public struct Result: @unchecked Sendable {
        public let addedSamples: [Sample]
        public init(addedSamples: [Sample]) { self.addedSamples = addedSamples }
    }
    public init(predicates: [HKSamplePredicate<Sample>], anchor: HKQueryAnchor?) {}
    public func results(for store: HKHealthStore) -> AsyncThrowingStream<Result, Error> {
        AsyncThrowingStream { continuation in
            if let qCont = continuation as? AsyncThrowingStream<HKAnchoredObjectQueryDescriptor<HKQuantitySample>.Result, Error>.Continuation {
                let qid = FakeHealthController.shared.registerQuery(qCont)
                qCont.onTermination = { _ in
                    FakeHealthController.shared.markStopped(qid)
                }
            } else {
                continuation.finish()
            }
        }
    }
}
"""

DESK_SWIFT_MAIN = r"""
import Combine
import CoreTransferable
import Foundation
import HealthKit
import UniformTypeIdentifiers

@MainActor
enum DeskRehearsal {
    static let relay = Relay()
    static let previewSession = PreviewSession()
    static var stopSink: AnyCancellable?
    static var handles: [String: CSVFile] = [:]

    static func parseSample(_ dict: [String: Any]) -> HKQuantitySample {
        let date: Date
        if let epoch = dict["epoch"] as? Double {
            date = Date(timeIntervalSince1970: epoch)
        } else {
            let age = dict["age"] as? Double ?? 0.01
            date = Date().addingTimeInterval(-age)
        }
        let bpm: Double
        switch dict["bpm_special"] as? String {
        case "nan": bpm = .nan
        case "inf": bpm = .infinity
        case "-inf": bpm = -.infinity
        default: bpm = dict["bpm"] as? Double ?? 72.0
        }
        let bundle = dict["bundle"] as? String ?? "com.apple.health.synthetic"
        let productNil = (dict["product_nil"] as? Bool) ?? false
        let product: String? = productNil ? nil : (dict["product"] as? String ?? "Watch7,1")
        let manual = (dict["manual"] as? Bool) ?? false
        let manualNum = (dict["manual_int"] as? Int).map { NSNumber(value: $0) }
        let explicitNilDevice = (dict["device_nil"] as? Bool) ?? false
        var device: HKDevice? = nil
        if let devDict = dict["device"] as? [String: Any] {
            device = HKDevice(
                name: devDict["name"] as? String,
                manufacturer: devDict["manufacturer"] as? String,
                model: devDict["model"] as? String,
                hardwareVersion: devDict["hardware"] as? String
            )
        }
        let sensorLocation = dict["sensor_location"] as? Int
        return HKQuantitySample(
            startDate: date,
            bpm: bpm,
            bundle: bundle,
            product: product,
            manual: manual,
            manualNumber: manualNum,
            device: device,
            explicitNilDevice: explicitNilDevice,
            sensorLocation: sensorLocation
        )
    }

    static func state() -> [String: Any] {
        var out: [String: Any] = [
            "active": relay.active,
            "status": relay.status,
            "sent": relay.sent,
            "skipped": relay.skipped,
            "exclusions": [
                "excluded": relay.exclusions.excluded,
                "unknown": relay.exclusions.unknown,
                "total": relay.exclusions.total,
                "lines": relay.exclusions.lines,
            ],
            "health": FakeHealthController.shared.snapshot(),
            "csv_loading": previewSession.loading,
            "csv_failed": previewSession.failed,
            "csv_minutes": previewSession.minutes,
            "csv_has_preview": previewSession.preview != nil,
            "csv_has_share_file": previewSession.shareFile != nil,
        ]
        if let f = relay.lastFailure {
            out["last_failure"] = f.rawValue
        } else {
            out["last_failure"] = NSNull()
        }
        if let latest = relay.latest {
            out["latest_utc"] = utcTimestamp(latest)
        }
        if let p = previewSession.preview {
            out["csv_rows"] = p.rows
            out["csv_exclusions"] = [
                "excluded": p.exclusions.excluded,
                "unknown": p.exclusions.unknown,
                "total": p.exclusions.total,
                "lines": p.exclusions.lines,
            ]
        } else {
            out["csv_rows"] = NSNull()
            out["csv_exclusions"] = NSNull()
        }
        return out
    }

    static func handle(_ cmd: [String: Any]) async -> [String: Any] {
        let op = cmd["op"] as? String ?? ""
        var extra: [String: Any] = [:]
        switch op {
        case "reset_health":
            stopSink = nil
            relay.stop()
            previewSession.clear()
            previewSession.setRelayActive(false)
            handles.removeAll()
            FakeHealthController.shared.reset()
        case "rapid_start_stop_auth":
            let link = cmd["link"] as! String
            FakeHealthController.shared.reset()
            relay.start(link, workout: false)
            relay.stop()
            try? await Task.sleep(for: .milliseconds(100))
        case "rapid_stop_on_ok":
            let link = cmd["link"] as! String
            FakeHealthController.shared.reset()
            stopSink = relay.$status.sink { value in
                if value == "Connected · waiting for Watch samples" {
                    stopSink = nil
                    relay.stop()
                }
            }
            relay.start(link, workout: false)
            let limit = Date().addingTimeInterval(3.0)
            while (relay.active || stopSink != nil) && Date() < limit {
                try? await Task.sleep(for: .milliseconds(10))
            }
            stopSink = nil
            try? await Task.sleep(for: .milliseconds(120))
        case "pair_desk":
            let link = cmd["link"] as! String
            FakeHealthController.shared.reset()
            relay.start(link, workout: false)
            let limit = Date().addingTimeInterval(5.0)
            while relay.active, !relay.status.hasPrefix("Connected"), Date() < limit {
                try? await Task.sleep(for: .milliseconds(10))
            }
            let qLimit = Date().addingTimeInterval(1.5)
            while ((FakeHealthController.shared.snapshot()["query_starts"] as? Int ?? 0) == 0) && Date() < qLimit {
                try? await Task.sleep(for: .milliseconds(10))
            }
        case "deliver":
            let qid = cmd["query_id"] as! Int
            let sample = parseSample(cmd)
            let delivered = FakeHealthController.shared.deliver(qid, samples: [sample])
            try? await Task.sleep(for: .milliseconds(120))
            extra["delivered"] = delivered
            extra["epoch"] = sample.startDate.timeIntervalSince1970
            extra["utc"] = utcTimestamp(sample.startDate)
        case "deliver_batch":
            let qid = cmd["query_id"] as! Int
            let specs = cmd["samples"] as? [[String: Any]] ?? []
            let samples = specs.map(parseSample)
            let delivered = FakeHealthController.shared.deliver(qid, samples: samples)
            try? await Task.sleep(for: .milliseconds(150))
            extra["delivered"] = delivered
            extra["utcs"] = samples.map { utcTimestamp($0.startDate) }
        case "tick":
            relay.tick()
            try? await Task.sleep(for: .milliseconds(30))
        case "stop":
            relay.stop()
            try? await Task.sleep(for: .milliseconds(50))
        case "csv_configure":
            let hold = (cmd["hold"] as? Bool) ?? false
            let specs = cmd["samples"] as? [[String: Any]] ?? []
            FakeHealthController.shared.configureOneShot(hold: hold, samples: specs.map(parseSample))
        case "csv_load":
            let start = cmd["start"] as! Double
            let duration = cmd["duration"] as! Double
            let interval = DateInterval(start: Date(timeIntervalSince1970: start), duration: duration)
            previewSession.load(interval)
            let waitMs = (cmd["wait_ms"] as? Int) ?? 60
            if waitMs > 0 {
                try? await Task.sleep(for: .milliseconds(waitMs))
            }
            if let key = cmd["capture_handle"] as? String, let file = previewSession.shareFile {
                handles[key] = file
            }
        case "csv_resolve":
            let id = cmd["id"] as! Int
            let ok = FakeHealthController.shared.resolveOneShot(id)
            extra["resolved"] = ok
            try? await Task.sleep(for: .milliseconds(60))
        case "csv_stop":
            previewSession.stop()
            try? await Task.sleep(for: .milliseconds(30))
        case "csv_clear":
            previewSession.clear()
            try? await Task.sleep(for: .milliseconds(30))
        case "csv_background":
            previewSession.handleBackground()
            try? await Task.sleep(for: .milliseconds(30))
        case "csv_select_minutes":
            previewSession.selectMinutes(cmd["minutes"] as! Int)
            try? await Task.sleep(for: .milliseconds(30))
        case "csv_set_relay_active":
            previewSession.setRelayActive(cmd["active"] as! Bool)
            try? await Task.sleep(for: .milliseconds(30))
        case "csv_export":
            let key = cmd["handle"] as! String
            guard let file = handles[key] else {
                extra["exported"] = false
                extra["error"] = "missing_handle"
                break
            }
            if #available(iOS 18.2, macCatalyst 18.2, *) {
                do {
                    let data = try await file.exported(as: .commaSeparatedText)
                    extra["exported"] = true
                    extra["csv"] = String(decoding: data, as: UTF8.self)
                } catch {
                    extra["exported"] = false
                    extra["error"] = String(describing: error)
                }
            } else {
                extra["exported"] = false
                extra["error"] = "CoreTransferable exported(as:) unavailable"
            }
        default:
            break
        }
        var out = state()
        for (k, v) in extra { out[k] = v }
        return out
    }
}

Thread.detachNewThread {
    while let line = readLine() {
        let sem = DispatchSemaphore(value: 0)
        let cmd = (try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any]) ?? [:]
        Task { @MainActor in
            let answer = await DeskRehearsal.handle(cmd)
            let data = try! JSONSerialization.data(withJSONObject: answer)
            print(String(decoding: data, as: UTF8.self))
            fflush(stdout)
            sem.signal()
        }
        sem.wait()
    }
    exit(0)
}
dispatchMain()
"""


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _parse_version_tuple(text):
    parts = [int(p) for p in re.findall(r"\d+", str(text or ""))[:2]]
    if not parts:
        return None
    return (parts[0], parts[1] if len(parts) > 1 else 0)


def _apply_lan_overlay_to_app(base_app_text, lan_app_text):
    """Apply multi-LAN Dashboard hunks from 63ec546:mac_app/app.py atop db59867:mac_app/app.py."""
    merged = base_app_text

    # 1. __init__ attributes (single context overlap between db59867 and 63ec546)
    init_old = "        self.link_dialog = None\n        self.watch_stamp = None\n"
    init_new = (
        "        self.link_dialog = self.lan_choice_dialog = None\n"
        "        self.lan_inventory_provider = None\n"
        "        self.receiver_factory = None\n"
        "        self.watch_stamp = None\n"
    )
    if merged.count(init_old) != 1:
        raise ValueError("Expected single 'self.link_dialog = None' in Dashboard.__init__ of base mac_app/app.py")
    merged = merged.replace(init_old, init_new, 1)

    # 2. Stylesheet QDialog addition
    css_old = "QComboBox QAbstractItemView, QMessageBox {background:#151e2a;}"
    css_new = "QComboBox QAbstractItemView, QMessageBox, QDialog {background:#151e2a;}"
    if merged.count(css_old) != 1:
        raise ValueError("Expected single stylesheet line in base mac_app/app.py")
    merged = merged.replace(css_old, css_new, 1)

    # 3. Extract exact unlink() + _lan_inventory() + link() section from 63ec546:mac_app/app.py
    lan_start = lan_app_text.index("    def unlink(self):\n")
    lan_end = lan_app_text.index("\n    def personalize(self):\n", lan_start)
    lan_block = lan_app_text[lan_start:lan_end]

    base_start = merged.index("    def unlink(self):\n")
    base_end = merged.index("\n    def personalize(self):\n", base_start)
    merged = merged[:base_start] + lan_block + merged[base_end:]
    return merged


def extract_mac_v3(dest, root, mac_ref=DEFAULT_MAC_REF, mac_lan_ref=DEFAULT_MAC_LAN_REF):
    """Extract Pulse v3 (mac_ref) overlaid with multi-LAN (mac_lan_ref) into dest."""
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for fname in MAC_BASE_FILES:
        raw = subprocess.check_output(
            ["git", "-C", str(root), "show", f"{mac_ref}:mac_app/{fname}"],
            timeout=15,
        )
        if fname == "app.py":
            lan_app_raw = subprocess.check_output(
                ["git", "-C", str(root), "show", f"{mac_lan_ref}:mac_app/app.py"],
                timeout=15,
            )
            merged = _apply_lan_overlay_to_app(
                raw.decode("utf-8"), lan_app_raw.decode("utf-8")
            ).encode("utf-8")
            (dest / fname).write_bytes(merged)
            hashes[f"mac_app/{fname}"] = _sha256_bytes(merged)
        else:
            (dest / fname).write_bytes(raw)
            hashes[f"mac_app/{fname}"] = _sha256_bytes(raw)
    for fname in MAC_LAN_FILES:
        raw = subprocess.check_output(
            ["git", "-C", str(root), "show", f"{mac_lan_ref}:mac_app/{fname}"],
            timeout=15,
        )
        (dest / fname).write_bytes(raw)
        hashes[f"mac_app/{fname}"] = _sha256_bytes(raw)
    return hashes


def _check_prerequisites(
    root,
    mac_ref,
    mac_lan_ref=DEFAULT_MAC_LAN_REF,
    mac_override_dir=None,
    watch_ref=None,
):
    """Check local offline prerequisites (cryptography>=42, swiftc, git refs)."""
    missing = []
    info = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
    }

    # 1. cryptography>=42 (required by real watch_relay.py TLS identity generation)
    try:
        import cryptography  # noqa: F401
        ver = getattr(cryptography, "__version__", "0")
        info["cryptography"] = ver
        parsed = _parse_version_tuple(ver)
        if not parsed or parsed < (42, 0):
            missing.append({
                "dependency": "cryptography>=42",
                "detail": f"Found cryptography {ver}, require >=42 for real Mac watch_relay.py TLS identity generation.",
                "action": "Run with a Python environment containing cryptography>=42 (e.g., .private/package/bin/python or a local venv).",
            })
    except ImportError:
        info["cryptography"] = None
        missing.append({
            "dependency": "cryptography>=42",
            "detail": "Python package 'cryptography' is not installed in the active interpreter.",
            "action": "Run with a Python that has cryptography>=42 (for example pulse-mac's .private/package/bin/python, or create a venv with 'python3 -m pip install cryptography>=42').",
        })

    # 2. swiftc & macOS SDK
    try:
        proc = subprocess.run(["swiftc", "--version"], capture_output=True, text=True, timeout=15)
        if proc.returncode == 0 and proc.stdout.strip():
            info["swiftc"] = proc.stdout.splitlines()[0].strip()
        else:
            missing.append({
                "dependency": "swiftc",
                "detail": (proc.stderr or proc.stdout).strip() or "swiftc exited non-zero",
                "action": "Install Xcode Command Line Tools (xcode-select --install) on macOS.",
            })
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        missing.append({
            "dependency": "swiftc",
            "detail": str(exc),
            "action": "Run on macOS with Xcode Command Line Tools installed.",
        })

    try:
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True, timeout=15).strip()
        info["sdk_path"] = sdk
        if not (pathlib.Path(sdk) / "System" / "iOSSupport").is_dir():
            missing.append({
                "dependency": "MacOSX SDK iOSSupport",
                "detail": f"Missing System/iOSSupport under {sdk} needed to compile Relay.swift and PhoneBridge.swift.",
                "action": "Ensure macOS Command Line Tools or Xcode SDK is intact.",
            })
    except Exception as exc:
        missing.append({
            "dependency": "xcrun SDK",
            "detail": str(exc),
            "action": "Run on macOS with Xcode Command Line Tools installed.",
        })

    # 3. WatchReference sources
    if watch_ref is not None:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", f"{watch_ref}^{{commit}}"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            missing.append({
                "dependency": f"git ref {watch_ref}",
                "detail": (proc.stderr or proc.stdout).strip() or f"Cannot resolve WatchReference ref {watch_ref}",
                "action": f"Ensure commit {watch_ref} is present in local git objects, or pass --watch-ref.",
            })
        else:
            wcommit = proc.stdout.strip()
            info["watch_commit"] = wcommit
            for fname in WATCH_EXTRACT_FILES:
                chk = subprocess.run(
                    ["git", "-C", str(root), "cat-file", "-e", f"{wcommit}:watch_reference/{fname}"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if chk.returncode != 0:
                    missing.append({
                        "dependency": f"{watch_ref}:watch_reference/{fname}",
                        "detail": f"File watch_reference/{fname} missing in commit {wcommit[:7]}",
                        "action": "Pass --watch-ref pointing to a commit with watch_reference/ Swift sources.",
                    })
    else:
        head_proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        info["watch_commit"] = head_proc.stdout.strip() if head_proc.returncode == 0 else None
        for fname in WATCH_EXTRACT_FILES:
            if not (pathlib.Path(root) / fname).is_file():
                missing.append({
                    "dependency": f"watch_reference/{fname}",
                    "detail": f"Missing required source file: {pathlib.Path(root) / fname}",
                    "action": "Pass --root pointing to a complete watch_reference directory.",
                })

    # 4. Pulse v3 + multi-LAN Mac sources (git show or override dir)
    if mac_override_dir is not None:
        override = pathlib.Path(mac_override_dir)
        info["mac_commit"] = f"override:{override.name}"
        info["mac_lan_commit"] = f"override:{override.name}"
        for fname in MAC_ALL_FILES:
            if not (override / fname).is_file():
                missing.append({
                    "dependency": f"mac_override/{fname}",
                    "detail": f"Missing {fname} in {override}",
                    "action": "Provide all required Pulse v3 + multi-LAN mac_app files in mac_override_dir.",
                })
    else:
        for ref_val, key, req_files in (
            (mac_ref, "mac_commit", MAC_BASE_FILES),
            (mac_lan_ref, "mac_lan_commit", (*MAC_LAN_FILES, "app.py")),
        ):
            proc = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--verify", f"{ref_val}^{{commit}}"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode != 0:
                missing.append({
                    "dependency": f"git ref {ref_val}",
                    "detail": (proc.stderr or proc.stdout).strip() or f"Cannot resolve {ref_val}",
                    "action": f"Ensure commit {ref_val} is present in local git objects.",
                })
            else:
                commit = proc.stdout.strip()
                info[key] = commit
                for fname in req_files:
                    chk = subprocess.run(
                        ["git", "-C", str(root), "cat-file", "-e", f"{commit}:mac_app/{fname}"],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    if chk.returncode != 0:
                        missing.append({
                            "dependency": f"{ref_val}:mac_app/{fname}",
                            "detail": f"File mac_app/{fname} missing in commit {commit[:7]}",
                            "action": f"Pass a valid commit ref containing mac_app/{fname}.",
                        })

    return missing, info


def _build_headless_qt_modules():
    """Minimal in-memory PySide6 stub so Pulse v3 app.py + lan_ui.py run headlessly without GUI."""
    hooks = {"on_dialog_exec": None, "on_msgbox_exec": None}

    class _Signal:
        def __init__(self):
            self._slots = []

        def connect(self, fn):
            self._slots.append(fn)

        def disconnect(self, fn=None):
            if fn is None:
                self._slots.clear()
            elif fn in self._slots:
                self._slots.remove(fn)

        def emit(self, *args, **kwargs):
            for fn in list(self._slots):
                try:
                    fn(*args, **kwargs)
                except TypeError:
                    fn()

    class _Style:
        def polish(self, _widget):
            pass

    class _Widget:
        def __init__(self, parent=None, *_args, **_kwargs):
            self._parent = parent
            self._enabled = True
            self._text = ""
            self._object_name = ""
            self._width = 1080
            self._height = 724
            self._style = _Style()
            self._deleted = False

        def setWindowTitle(self, title):
            self._title = title

        def setMinimumSize(self, _w, _h):
            pass

        def setMinimumWidth(self, _w):
            pass

        def resize(self, w, h):
            self._width, self._height = w, h

        def width(self):
            return self._width

        def height(self):
            return self._height

        def setStyleSheet(self, _css):
            pass

        def setGeometry(self, *_args):
            pass

        def setEnabled(self, value):
            self._enabled = bool(value)

        def isEnabled(self):
            return self._enabled

        def setObjectName(self, name):
            self._object_name = name

        def style(self):
            return self._style

        def update(self):
            pass

        def isMinimized(self):
            return False

        def rect(self):
            return (0, 0, self._width, self._height)

        def close(self):
            pass

        def deleteLater(self):
            self._deleted = True

    class _Label(_Widget):
        def __init__(self, text="", parent=None):
            super().__init__(parent)
            self._text = text

        def setWordWrap(self, _wrap):
            pass

        def text(self):
            return self._text

    class _Layout:
        def __init__(self, _parent=None):
            self._items = []

        def addWidget(self, w):
            self._items.append(w)

        def addLayout(self, lay):
            self._items.append(lay)

        def addStretch(self, _n=0):
            pass

    class _Dialog(_Widget):
        Accepted = 1
        Rejected = 0

        def __init__(self, parent=None):
            super().__init__(parent)
            self._modal = False
            self._result = _Dialog.Rejected

        def setModal(self, val):
            self._modal = bool(val)

        def accept(self):
            self._result = _Dialog.Accepted

        def reject(self):
            self._result = _Dialog.Rejected

        def exec(self):
            cb = hooks.get("on_dialog_exec")
            if cb is not None:
                cb(self)
            return self._result

    class _PushButton(_Widget):
        def __init__(self, text="", parent=None):
            super().__init__(parent)
            self._text = text
            self.clicked = _Signal()
            self._default = False

        def setText(self, text):
            self._text = text

        def text(self):
            return self._text

        def setDefault(self, val):
            self._default = bool(val)

        def setAutoDefault(self, _val):
            pass

        def click(self):
            if self._enabled:
                self.clicked.emit()

    class _ComboBox(_Widget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._items = []
            self._idx = 0
            self.currentIndexChanged = _Signal()

        def addItem(self, label, data=None):
            self._items.append((label, data))

        def clear(self):
            self._items.clear()
            self._idx = 0

        def count(self):
            return len(self._items)

        def currentIndex(self):
            return self._idx

        def setCurrentIndex(self, idx):
            self._idx = idx
            self.currentIndexChanged.emit(idx)

        def currentData(self):
            if 0 <= self._idx < len(self._items):
                return self._items[self._idx][1]
            return None

        def itemText(self, idx):
            return self._items[idx][0]

        def itemData(self, idx):
            return self._items[idx][1]

    class _LineEdit(_Widget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.textEdited = _Signal()
            self.returnPressed = _Signal()

        def setMaxLength(self, _n):
            pass

        def setPlaceholderText(self, _t):
            pass

        def text(self):
            return self._text

        def setText(self, text):
            self._text = text

        def clear(self):
            self._text = ""

    class _Timer:
        def __init__(self, _parent=None, interval=100):
            self.interval = interval
            self.timeout = _Signal()
            self.stopped = False

        def start(self):
            self.stopped = False

        def stop(self):
            self.stopped = True

        @staticmethod
        def singleShot(_ms, fn):
            fn()

    class _App:
        _inst = None

        def __init__(self, _argv=None):
            self.applicationStateChanged = _Signal()
            self.aboutToQuit = _Signal()
            _App._inst = self

        @classmethod
        def instance(cls):
            if cls._inst is None:
                cls._inst = cls([])
            return cls._inst

    class _Image:
        Format_BGR888 = 1

        def __init__(self, data, w, h, bpl, fmt):
            self.data = bytes(data)
            self.size = (w, h, bpl, fmt)

        def copy(self):
            return _Image(self.data, *self.size)

    class _MessageBox(_Widget):
        Yes = 1
        No = 2

        def __init__(self, parent=None):
            super().__init__(parent)
            self._info_text = ""
            self._rejected = False

        def setText(self, text):
            self._text = text

        def text(self):
            return self._text

        def setInformativeText(self, text):
            self._info_text = text

        def informativeText(self):
            return self._info_text

        def setTextInteractionFlags(self, _flags):
            pass

        def exec(self):
            cb = hooks.get("on_msgbox_exec")
            if cb is not None:
                cb(self)
            return 0

        def reject(self):
            self._rejected = True

        @staticmethod
        def question(*_args, **_kwargs):
            return _MessageBox.No

    class _FileDialog:
        @staticmethod
        def getOpenFileName(*_args, **_kwargs):
            return ("", "")

        @staticmethod
        def getSaveFileName(*_args, **_kwargs):
            return ("", "")

    class _Qt:
        ApplicationHidden = 1
        ApplicationSuspended = 2
        NoPen = 0
        ElideRight = 1
        TextSelectableByMouse = 1

    class _Event:
        WindowStateChange = 105

    class _Process(_Widget):
        pass

    class _StubDraw:
        DemiBold = 63
        Normal = 50
        Antialiasing = 1
        SmoothPixmapTransform = 2

        def __init__(self, *args, **kwargs):
            pass

    pyside6 = types.ModuleType("PySide6")
    qtcore = types.ModuleType("PySide6.QtCore")
    qtgui = types.ModuleType("PySide6.QtGui")
    qtwidgets = types.ModuleType("PySide6.QtWidgets")

    qtcore.QEvent = _Event
    qtcore.QProcess = _Process
    qtcore.QTimer = _Timer
    qtcore.Qt = _Qt
    qtcore.QPointF = _StubDraw
    qtcore.QRectF = _StubDraw

    qtgui.QImage = _Image
    qtgui.QColor = _StubDraw
    qtgui.QFont = _StubDraw
    qtgui.QPainter = _StubDraw
    qtgui.QPainterPath = _StubDraw
    qtgui.QPen = _StubDraw

    qtwidgets.QApplication = _App
    qtwidgets.QComboBox = _ComboBox
    qtwidgets.QDialog = _Dialog
    qtwidgets.QFileDialog = _FileDialog
    qtwidgets.QHBoxLayout = _Layout
    qtwidgets.QLabel = _Label
    qtwidgets.QLineEdit = _LineEdit
    qtwidgets.QMessageBox = _MessageBox
    qtwidgets.QPushButton = _PushButton
    qtwidgets.QVBoxLayout = _Layout
    qtwidgets.QWidget = _Widget

    pyside6.QtCore = qtcore
    pyside6.QtGui = qtgui
    pyside6.QtWidgets = qtwidgets

    return {
        "PySide6": pyside6,
        "PySide6.QtCore": qtcore,
        "PySide6.QtGui": qtgui,
        "PySide6.QtWidgets": qtwidgets,
    }, hooks


class _IsolatedMacV3:
    """Extracts and loads Pulse v3 (db59867) + multi-LAN (63ec546) in an isolated temp package."""

    def __init__(self, root, mac_ref, mac_lan_ref, work_dir, mac_override_dir=None):
        self.root = pathlib.Path(root)
        self.mac_ref = mac_ref
        self.mac_lan_ref = mac_lan_ref
        self.work_dir = pathlib.Path(work_dir)
        self.mac_override_dir = pathlib.Path(mac_override_dir) if mac_override_dir else None
        self.pkg_name = f"_isolated_mac_v3_{abs(hash((str(self.work_dir), time.monotonic_ns())))}"
        self.pkg_dir = self.work_dir / self.pkg_name
        self.hashes = {}
        self._saved_modules = {}
        self.qt_hooks = {}
        self.lan = None
        self.lan_ui = None
        self.watch_relay = None
        self.session = None
        self.charts = None
        self.app = None
        self.used_qt_stub = False

    def __enter__(self):
        self.pkg_dir.mkdir(parents=True, exist_ok=True)
        if self.mac_override_dir is not None:
            for fname in MAC_ALL_FILES:
                raw = (self.mac_override_dir / fname).read_bytes()
                (self.pkg_dir / fname).write_bytes(raw)
                self.hashes[f"mac_app/{fname}"] = _sha256_bytes(raw)
        else:
            self.hashes = extract_mac_v3(
                self.pkg_dir,
                self.root,
                mac_ref=self.mac_ref,
                mac_lan_ref=self.mac_lan_ref,
            )

        # Hard-blocked native camera bridge: never discover, check, or open cameras in dryrun.
        (self.pkg_dir / "native.py").write_text(
            "def discover():\n"
            "    raise AssertionError('Camera discovery is forbidden during offline rehearsal')\n"
            "def auth_status():\n"
            "    raise AssertionError('Camera authorization probing is forbidden during offline rehearsal')\n"
            "def bridge():\n"
            "    raise AssertionError('Native camera bridge is forbidden during offline rehearsal')\n"
        )

        qt_mods, hooks = _build_headless_qt_modules()
        self.qt_hooks = hooks
        self.used_qt_stub = True
        for name, mod in qt_mods.items():
            self._saved_modules[name] = sys.modules.get(name)
            sys.modules[name] = mod

        sys.path.insert(0, str(self.work_dir))
        try:
            self.lan = self._load_sub("lan")
            self.lan_ui = self._load_sub("lan_ui")
            self.watch_relay = self._load_sub("watch_relay")
            self.session = self._load_sub("session")
            self.charts = self._load_sub("charts")
            self._load_sub("preflight")
            self._load_sub("camera_status")
            self.app = self._load_sub("app")
        finally:
            if str(self.work_dir) in sys.path:
                sys.path.remove(str(self.work_dir))
        return self

    def _load_sub(self, sub):
        pkg_init = self.pkg_dir / "__init__.py"
        if self.pkg_name not in sys.modules:
            spec = importlib.util.spec_from_file_location(
                self.pkg_name, str(pkg_init), submodule_search_locations=[str(self.pkg_dir)]
            )
            pkg_mod = importlib.util.module_from_spec(spec)
            sys.modules[self.pkg_name] = pkg_mod
            spec.loader.exec_module(pkg_mod)
        full = f"{self.pkg_name}.{sub}"
        spec = importlib.util.spec_from_file_location(full, str(self.pkg_dir / f"{sub}.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[full] = mod
        spec.loader.exec_module(mod)
        return mod

    def __exit__(self, exc_type, exc, tb):
        for name in list(sys.modules):
            if name == self.pkg_name or name.startswith(self.pkg_name + "."):
                sys.modules.pop(name, None)
        for name, prev in self._saved_modules.items():
            if prev is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev


class _FakeProc:
    def closeWriteChannel(self):
        pass

    def waitForFinished(self, _ms):
        return True

    def kill(self):
        pass

    def deleteLater(self):
        pass


class _CloseEvent:
    def __init__(self):
        self.accepted = False

    def accept(self):
        self.accepted = True


def _make_dashboard(mac):
    ui = mac.app.Dashboard()
    ui.proc = _FakeProc()
    ui.started = time.monotonic()
    ui.offset = time.time() - ui.started
    ui.reading_id = 0
    ui.last_frame = ui.started
    ui.watch_state = "Offline"
    ui.watch_stamp = None
    return ui


def _synth_result(window_end_mono, bpm=74.0, reading_id=1, status="accepted"):
    return {
        "window_start": window_end_mono - 20.0,
        "window_end": window_end_mono,
        "bpm": bpm,
        "reading_id": reading_id,
        "status": status,
        "progress": 1.0,
        "trace": [0.1, 0.2],
        "bpm_axis": [60.0, 74.0, 90.0],
        "scores": [0.1, 0.9, 0.1],
    }


def _feed_window(ui, window_end_utc, bpm=74.0, reading_id=1, status="accepted"):
    now_mono = time.monotonic()
    ui.last_frame = now_mono
    end_mono = window_end_utc - ui.offset
    meta = {
        "time": now_mono,
        "w": 1,
        "h": 1,
        "result": _synth_result(end_mono, bpm=bpm, reading_id=reading_id, status=status),
    }
    ui.accept(meta, bytes(3))


def _charts_history_detail(mac, ui):
    pair = max(ui.session.pairs, key=lambda w: w.end, default=None)
    if not pair:
        return "History   /   No matched reference", None
    detail = (
        f"History   {mac.charts.local(pair.start)} – {mac.charts.local(pair.end)}"
        f"    /    Watch {mac.charts.local(pair.observed)}   ·   {pair.source}"
    )
    delta_text = f"{pair.delta:+.1f}"
    return detail, delta_text


def _prepare_watch_sources(root, work_dir, watch_ref=None):
    root = pathlib.Path(root)
    hashes = {}
    if watch_ref is not None:
        dest = pathlib.Path(work_dir) / "watch_src"
        dest.mkdir(parents=True, exist_ok=True)
        for fname in WATCH_EXTRACT_FILES:
            raw = subprocess.check_output(
                ["git", "-C", str(root), "show", f"{watch_ref}:watch_reference/{fname}"],
                timeout=15,
            )
            (dest / fname).write_bytes(raw)
            hashes[f"watch_reference/{fname}"] = _sha256_bytes(raw)
        return dest, hashes
    for fname in WATCH_EXTRACT_FILES:
        hashes[f"watch_reference/{fname}"] = _sha256_bytes((root / fname).read_bytes())
    return root, hashes


def _sdk_flags():
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True, timeout=15).strip()
    support = sdk + "/System/iOSSupport"
    return [
        "-target",
        f"{platform.machine()}-apple-ios17.0-macabi",
        "-sdk",
        sdk,
        "-Fsystem",
        support + "/System/Library/Frameworks",
        "-I",
        support + "/usr/lib/swift",
        "-L",
        support + "/usr/lib/swift",
    ]


def _compile_desk_harness(watch_src, work_dir):
    watch_src = pathlib.Path(watch_src)
    work_dir = pathlib.Path(work_dir)
    sdk_flags = _sdk_flags()
    hk_dir = work_dir / "hkmod"
    hk_dir.mkdir(exist_ok=True)
    hk_src = hk_dir / "HealthKit.swift"
    hk_src.write_text(SYNTHETIC_HEALTHKIT_SWIFT)
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-suppress-warnings",
            "-module-name",
            "HealthKit",
            "-emit-module",
            "-emit-library",
            "-parse-as-library",
            str(hk_src),
            "-o",
            str(hk_dir / "libHealthKit.dylib"),
            "-emit-module-path",
            str(hk_dir / "HealthKit.swiftmodule"),
            *sdk_flags,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )

    desk_dir = work_dir / "desk"
    desk_dir.mkdir(exist_ok=True)
    pairing_src = (watch_src / "Pairing.swift").read_text()
    if "octets[0] == 10 ||" in pairing_src:
        loopback_pairing = pairing_src.replace(
            "octets[0] == 10 ||",
            'host == "127.0.0.1" || octets[0] == 10 ||',
            1,
        )
    else:
        loopback_pairing = pairing_src
    pairing_tmp = desk_dir / "PairingLoopback.swift"
    pairing_tmp.write_text(loopback_pairing)
    desk_main = desk_dir / "main.swift"
    desk_main.write_text(DESK_SWIFT_MAIN)
    desk_bin = work_dir / "desk_swift"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-suppress-warnings",
            *(str(watch_src / f) for f in SWIFT_PHONE_FILES),
            str(pairing_tmp),
            str(desk_main),
            "-I",
            str(hk_dir),
            "-L",
            str(hk_dir),
            "-lHealthKit",
            "-Xlinker",
            "-rpath",
            "-Xlinker",
            str(hk_dir),
            *sdk_flags,
            "-o",
            str(desk_bin),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=90,
    )
    return desk_bin


class _LoopbackProxy:
    """Loopback-only proxy supporting asymmetric Mac->Phone drops (PONG loss)."""

    def __init__(self, pairing):
        url = urllib.parse.urlsplit(pairing)
        self.lock = threading.Lock()
        self.drop_to_phone = False
        self.stop_event = threading.Event()
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(0.5)
        self._listener = listener
        self.pairing = pairing.replace(f":{url.port}/", f":{listener.getsockname()[1]}/")
        self._thread = threading.Thread(
            target=self._run, args=(listener, (url.hostname, url.port)), daemon=True
        )
        self._thread.start()

    def _run(self, listener, target):
        try:
            while not self.stop_event.is_set():
                try:
                    phone, _ = listener.accept()
                    break
                except socket.timeout:
                    continue
            else:
                return
            with phone, socket.create_connection(target, timeout=3) as mac:
                while not self.stop_event.is_set():
                    for ready in select.select([phone, mac], [], [], 0.05)[0]:
                        data = ready.recv(65536)
                        if not data:
                            return
                        with self.lock:
                            drop = (ready is mac and self.drop_to_phone)
                        if drop:
                            continue
                        (mac if ready is phone else phone).sendall(data)
        except OSError:
            pass
        finally:
            try:
                listener.close()
            except OSError:
                pass

    def set_drop_to_phone(self, drop):
        with self.lock:
            self.drop_to_phone = bool(drop)

    def close(self):
        self.stop_event.set()
        try:
            self._listener.close()
        except OSError:
            pass


class _BadTLSServer:
    """Loopback TLS server that drops immediately after receiving token (expired handshake)."""

    def __init__(self, context_fn):
        context, pin = context_fn()
        self.token = "c" * 32
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(5)
        port = self.listener.getsockname()[1]
        self.pairing = f"watchref://127.0.0.1:{port}/{pin}/{self.token}"
        self.done = threading.Event()
        threading.Thread(target=self._run, args=(context,), daemon=True).start()

    def _run(self, context):
        try:
            with self.listener:
                raw, _ = self.listener.accept()
                with raw, context.wrap_socket(raw, server_side=True) as client:
                    client.settimeout(4)
                    _ = client.recv(64)
                    return
        except OSError:
            pass
        finally:
            self.done.set()

    def close(self):
        try:
            self.listener.close()
        except OSError:
            pass


class _DeskProcess:
    def __init__(self, binary, tmpdir=None):
        env = dict(os.environ)
        if tmpdir is not None:
            env["TMPDIR"] = str(tmpdir)
        self.proc = subprocess.Popen(
            [str(binary)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )

    def cmd(self, op, **kwargs):
        payload = {"op": op, **kwargs}
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()
            raise RuntimeError(f"desk_swift exited unexpectedly: {err}")
        return json.loads(line)

    def close(self):
        try:
            self.proc.kill()
        except OSError:
            pass
        try:
            self.proc.communicate(timeout=5)
        except Exception:
            pass


def _compile_swift_harnesses(root, work_dir):
    root = pathlib.Path(root)
    work_dir = pathlib.Path(work_dir)

    # 1. Native macOS binary with 100% UNMODIFIED Pairing.swift, Reference.swift, WorkoutWire.swift
    contract_dir = work_dir / "contract"
    contract_dir.mkdir(exist_ok=True)
    contract_main = contract_dir / "main.swift"
    contract_main.write_text(CONTRACT_SWIFT_MAIN)
    contract_bin = work_dir / "contract_swift"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-suppress-warnings",
            str(root / "Reference.swift"),
            str(root / "Pairing.swift"),
            str(root / "WorkoutWire.swift"),
            str(contract_main),
            "-o",
            str(contract_bin),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )

    # 2. Mac Catalyst binary exercising real Relay.swift, PhoneBridge.swift, WorkoutWire.swift, Reference.swift.
    pairing_src = (root / "Pairing.swift").read_text()
    if "octets[0] == 10 ||" in pairing_src:
        loopback_pairing = pairing_src.replace(
            "octets[0] == 10 ||",
            'host == "127.0.0.1" || octets[0] == 10 ||',
            1,
        )
    else:
        loopback_pairing = pairing_src
    relay_dir = work_dir / "relay"
    relay_dir.mkdir(exist_ok=True)
    pairing_tmp = relay_dir / "PairingLoopback.swift"
    pairing_tmp.write_text(loopback_pairing)
    relay_main = relay_dir / "main.swift"
    relay_main.write_text(RELAY_SWIFT_MAIN)
    relay_bin = work_dir / "relay_swift"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-suppress-warnings",
            *_sdk_flags(),
            *(str(root / f) for f in SWIFT_PHONE_FILES),
            str(pairing_tmp),
            str(relay_main),
            "-o",
            str(relay_bin),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=90,
    )
    return contract_bin, relay_bin


def _run_contract_swift(binary, flag, payload):
    proc = subprocess.run(
        [str(binary), flag],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    return json.loads(proc.stdout)


class _StreamClient:
    def __init__(self, binary):
        self.proc = subprocess.Popen(
            [str(binary), "--stream"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def req(self, payload):
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()
            raise RuntimeError(f"contract_swift --stream exited unexpectedly: {err}")
        return json.loads(line)

    def close(self):
        try:
            self.req({"cmd": "close"})
        except Exception:
            pass
        try:
            self.proc.kill()
        except OSError:
            pass
        try:
            self.proc.communicate(timeout=5)
        except Exception:
            pass


class _RelayProcess:
    def __init__(self, binary):
        self.proc = subprocess.Popen(
            [str(binary)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def cmd(self, *words):
        self.proc.stdin.write(json.dumps([str(w) for w in words]) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()
            raise RuntimeError(f"relay_swift exited unexpectedly: {err}")
        return json.loads(line)

    def close(self):
        try:
            self.proc.kill()
        except OSError:
            pass
        try:
            self.proc.communicate(timeout=5)
        except Exception:
            pass


def _wait_receiver_status(receiver, expected, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if receiver.status == expected:
            return True
        time.sleep(0.01)
    return receiver.status == expected


def _parse_watchref(link):
    url = urllib.parse.urlsplit(link)
    _, pin, token = url.path.split("/")
    return url.hostname, url.port, pin, token


def _link_secrets(link):
    url = urllib.parse.urlsplit(link.strip())
    parts = [p for p in url.path.split("/") if p]
    needles = ["watchref://"]
    if url.hostname:
        needles.append(url.hostname)
    if url.port:
        needles.append(str(url.port))
    for part in parts:
        needles.append(part)
        if len(part) >= 12:
            needles.append(part[:12])
            needles.append(part[-12:])
    return needles


def _check_fresh_link_and_privacy(failures, label, status, link):
    low = (status or "").lower()
    if not ("fresh" in low and "link" in low and "mac" in low):
        failures.append(f"{label}: status lacks regenerate-fresh-link guidance: {status!r}")
    leaked = [s for s in _link_secrets(link) if s in (status or "")]
    if leaked:
        failures.append(f"{label}: status leaked private link secrets: {leaked}")


def _load_standalone_watch_relay(watch_src):
    spec = importlib.util.spec_from_file_location(
        f"_standalone_watch_relay_{time.monotonic_ns()}",
        str(pathlib.Path(watch_src) / "watch_relay.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _diag(check_id):
    mapping = {
        "mac_v3_receiver_parity_and_multi_lan": "multi_lan_binding",
        "pairing_uri_validation": "invalid_pairing_uri",
        "wrong_tls_pin": "wrong_tls_pin",
        "wrong_bearer_token": "wrong_bearer_token",
        "expired_refused_reused_link_recovery": "expired_refused_reused_recovery",
        "excluded_external_sensor_and_source_attribution": "source_provenance",
        "future_clock_skew": "clock_skew_future",
        "first_provisional_comparison_workout": "no_provisional_match",
        "timing_and_abstention_boundaries": "no_provisional_match",
        "stale_freshness_and_historical_match": "stale_watch_display",
        "csv_fallback_and_private_export": "stale_watch_display",
        "csv_preview_cancellation_and_revocation": "csv_cancellation",
        "clean_teardown_and_history_retention": "expired_refused_reused_recovery",
        "desk_cancellation_stop_and_timeout": "desk_cancellation",
    }
    key = mapping.get(check_id)
    for item in DIAGNOSTICS_GUIDE:
        if item["id"] == key:
            return item["action"]
    return "Inspect observed failure details and re-run after fixing the contract mismatch."


def _record(checks, check_id, category, ok, observed, failures=None):
    checks.append({
        "id": check_id,
        "category": category,
        "ok": bool(ok),
        "observed": observed,
        "failures": list(failures or []),
        "diagnostic": _diag(check_id),
    })


def run_rehearsal(
    root=None,
    mac_ref=DEFAULT_MAC_REF,
    mac_lan_ref=DEFAULT_MAC_LAN_REF,
    mac_override_dir=None,
    watch_ref=None,
    only="",
):
    """Run the full isolated offline rehearsal and return a structured result dictionary."""
    root = pathlib.Path(root) if root else pathlib.Path(__file__).resolve().parent
    missing, host_info = _check_prerequisites(
        root,
        mac_ref,
        mac_lan_ref=mac_lan_ref,
        mac_override_dir=mac_override_dir,
        watch_ref=watch_ref,
    )
    if missing:
        return {
            "ok": False,
            "exit_code": 2,
            "watch_ref": watch_ref,
            "watch_commit": host_info.get("watch_commit"),
            "mac_ref": mac_ref,
            "mac_commit": host_info.get("mac_commit"),
            "mac_lan_ref": mac_lan_ref,
            "mac_lan_commit": host_info.get("mac_lan_commit"),
            "root": str(root),
            "host": host_info,
            "provenance": None,
            "prerequisites_missing": missing,
            "checks": [],
            "diagnostics_guide": DIAGNOSTICS_GUIDE,
        }

    checks = []

    def want(check_id):
        return (not only) or (only in check_id)

    need_desk_bin = any(
        want(cid)
        for cid in (
            "excluded_external_sensor_and_source_attribution",
            "csv_preview_cancellation_and_revocation",
            "desk_cancellation_stop_and_timeout",
        )
    )

    with tempfile.TemporaryDirectory(prefix="watch_v3_dryrun_") as tmp:
        work = pathlib.Path(tmp)
        watch_src, watch_hashes = _prepare_watch_sources(root, work, watch_ref=watch_ref)
        try:
            contract_bin, relay_bin = _compile_swift_harnesses(watch_src, work)
            desk_bin = _compile_desk_harness(watch_src, work) if need_desk_bin else None
        except subprocess.CalledProcessError as exc:
            return {
                "ok": False,
                "exit_code": 1,
                "watch_ref": watch_ref,
                "watch_commit": host_info.get("watch_commit"),
                "mac_ref": mac_ref,
                "mac_commit": host_info.get("mac_commit"),
                "mac_lan_ref": mac_lan_ref,
                "mac_lan_commit": host_info.get("mac_lan_commit"),
                "root": str(root),
                "host": host_info,
                "provenance": {
                    "watch_source": f"git:{watch_ref}" if watch_ref else "worktree",
                    "watch_ref": watch_ref,
                    "watch_commit": host_info.get("watch_commit"),
                    "watch_files_sha256": watch_hashes,
                    "mac_source": f"override:{mac_override_dir}" if mac_override_dir else f"git:{mac_ref}+{mac_lan_ref}",
                    "mac_ref": mac_ref,
                    "mac_commit": host_info.get("mac_commit"),
                    "mac_lan_ref": mac_lan_ref,
                    "mac_lan_commit": host_info.get("mac_lan_commit"),
                },
                "prerequisites_missing": [],
                "checks": [{
                    "id": "swift_compile",
                    "category": "parity",
                    "ok": False,
                    "observed": {"stderr": (exc.stderr or exc.stdout or "").strip()},
                    "failures": ["Failed to compile WatchReference Swift sources in isolated temp dir"],
                    "diagnostic": "Check WatchReference Swift syntax, schema compatibility, and macOS CLT SDK installation.",
                }],
                "diagnostics_guide": DIAGNOSTICS_GUIDE,
            }

        with _IsolatedMacV3(
            root, mac_ref, mac_lan_ref, work, mac_override_dir=mac_override_dir
        ) as mac:
            Receiver = mac.watch_relay.Receiver
            Session = mac.session.Session
            host_info["isolated_hashes"] = dict(mac.hashes)
            host_info["watch_hashes"] = dict(watch_hashes)
            host_info["used_headless_qt_stub"] = mac.used_qt_stub
            provenance = {
                "watch_source": f"git:{watch_ref}" if watch_ref else "worktree",
                "watch_ref": watch_ref,
                "watch_commit": host_info.get("watch_commit"),
                "watch_files_sha256": dict(watch_hashes),
                "mac_source": f"override:{mac_override_dir}" if mac_override_dir else f"git:{mac_ref}+{mac_lan_ref}",
                "mac_ref": mac_ref,
                "mac_commit": host_info.get("mac_commit"),
                "mac_lan_ref": mac_lan_ref,
                "mac_lan_commit": host_info.get("mac_lan_commit"),
                "mac_files_sha256": dict(mac.hashes),
            }

            # 1. Mac v3 + multi-LAN wire-protocol parity & explicit LAN binding
            if want("mac_v3_receiver_parity_and_multi_lan"):
                failures = []
                standalone_wr = _load_standalone_watch_relay(watch_src)

                # (a) Wire-protocol _sample parity across standalone & Mac v3 multi-LAN watch_relay
                sample_vectors = [
                    ('{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":72.5}\n', True),
                    ('{"timestamp_utc":"2026-01-02T03:04:05.000Z","bpm":300}\n', True),
                    ('{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":false}\n', False),
                    ('{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":300.1}\n', False),
                    ('{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":0}\n', False),
                    ('{"timestamp_utc":"2026-01-02T03:04:05Z","bpm":72.5}\n', False),
                    ('{"timestamp":"2026-01-02T03:04:05.125Z","bpm":72.5}\n', False),
                ]
                for payload, should_ok in sample_vectors:
                    for mod_name, mod_obj in (("watch_reference", standalone_wr), ("mac_v3", mac.watch_relay)):
                        try:
                            parsed = mod_obj._sample(payload)
                            if not should_ok:
                                failures.append(f"{mod_name}._sample unexpectedly accepted {payload.strip()}")
                        except ValueError:
                            if should_ok:
                                failures.append(f"{mod_name}._sample unexpectedly rejected {payload.strip()}")
                    if should_ok:
                        if standalone_wr._sample(payload) != mac.watch_relay._sample(payload):
                            failures.append(f"_sample mismatch between standalone and mac_v3 on {payload.strip()}")

                # (b) Reject non-private explicit bind hosts; allow loopback for rehearsal
                rejected_hosts = {}
                for bad_host in ("0.0.0.0", "8.8.8.8", "169.254.1.1"):
                    r = Receiver(bad_host)
                    try:
                        r.start()
                        r.close()
                        rejected_hosts[bad_host] = False
                        failures.append(f"Receiver({bad_host!r}) unexpectedly started")
                    except ValueError:
                        rejected_hosts[bad_host] = True

                r_ok = Receiver("127.0.0.1")
                try:
                    link = r_ok.start()
                    host, port, pin, token = _parse_watchref(link)
                    uri_ok = (
                        host == "127.0.0.1"
                        and 1 <= port <= 65535
                        and bool(re.fullmatch(r"[a-f0-9]{64}", pin))
                        and bool(re.fullmatch(r"[a-f0-9]{32}", token))
                        and r_ok.status == "waiting"
                    )
                    if not uri_ok:
                        failures.append(f"Unexpected Receiver.start() URI or status: {r_ok.status}")
                finally:
                    r_ok.close()

                # (c) Multi-LAN inventory evaluation: USB Ethernet en5 accepted; non-LAN excluded
                IR = mac.lan.InterfaceRecord
                usb_and_noise = [
                    IR("en5", ("192.168.50.14",), hardware_port="USB 10/100/1000 LAN", is_up=True, is_running=True, status="active"),
                    IR("utun3", ("10.8.0.2",), hardware_port="", is_up=True, is_running=True, is_point_to_point=True, status="active"),
                    IR("bridge0", ("192.168.2.1",), hardware_port="Thunderbolt Bridge", is_up=True, is_running=True, status="active"),
                    IR("lo0", ("127.0.0.1",), hardware_port="", is_up=True, is_running=True, is_loopback=True, status="active"),
                    IR("en0", ("169.254.4.9",), hardware_port="Wi-Fi", is_up=True, is_running=True, status="active"),
                    IR("en4", ("100.64.1.5",), hardware_port="USB LAN", is_up=True, is_running=True, status="active"),
                    IR("en6", ("172.20.10.2",), hardware_port="iPhone USB", is_up=True, is_running=True, status="active"),
                    IR("en8", ("192.168.99.2",), hardware_port="Bluetooth PAN", is_up=True, is_running=True, status="active"),
                    IR("en9", ("10.10.10.2",), hardware_port="Thunderbolt 1", is_up=True, is_running=True, status="active"),
                    IR("en10", ("192.168.77.5",), hardware_port="USB Ethernet", is_up=True, is_running=False, status="inactive"),
                ]
                usb_inv = mac.lan.evaluate_inventory(usb_and_noise)
                if [c.interface for c in usb_inv.candidates] != ["en5"]:
                    failures.append(f"Expected only USB Ethernet en5 candidate, got {[c.interface for c in usb_inv.candidates]}")
                if len(usb_inv.excluded) < 9:
                    failures.append(f"Expected >=9 excluded non-LAN interfaces, got {len(usb_inv.excluded)}")

                # (d) Multiple private LANs (Wi-Fi en0 + USB Ethernet en5) require explicit selection
                multi_records = [
                    IR("en0", ("192.168.1.24",), hardware_port="Wi-Fi", is_up=True, is_running=True, status="active"),
                    IR("en5", ("192.168.50.14",), hardware_port="USB 10/100/1000 LAN", is_up=True, is_running=True, status="active"),
                    IR("utun3", ("10.8.0.2",), hardware_port="", is_up=True, is_running=True, is_point_to_point=True, status="active"),
                ]
                multi_inv = mac.lan.evaluate_inventory(multi_records)
                if not multi_inv.requires_explicit_choice or len(multi_inv.candidates) != 2:
                    failures.append(f"Expected 2 multi-LAN candidates requiring explicit choice, got {multi_inv}")

                sockets_opened = []

                class _FakeBindSocket:
                    def __init__(self):
                        self.bound = None
                        self.closed = False
                        sockets_opened.append(self)

                    def setsockopt(self, *_args):
                        pass

                    def bind(self, addr):
                        self.bound = addr

                    def listen(self, _n):
                        pass

                    def settimeout(self, _t):
                        pass

                    def getsockname(self):
                        return (self.bound[0], 54321)

                    def accept(self):
                        time.sleep(0.05)
                        raise socket.timeout()

                    def close(self):
                        self.closed = True

                # Unspecified multi-LAN bind MUST fail with MultipleLanChoicesError and open 0 sockets
                r_ambig = Receiver(inventory=multi_inv, socket_factory=_FakeBindSocket)
                try:
                    r_ambig.start()
                    r_ambig.close()
                    failures.append("Receiver(inventory=multi_inv) unexpectedly auto-bound without explicit choice")
                except mac.lan.MultipleLanChoicesError:
                    pass
                if sockets_opened:
                    failures.append(f"Ambiguous multi-LAN opened {len(sockets_opened)} socket(s) before choice")

                # Explicit USB Ethernet selection binds to exact chosen address via injected socket
                r_usb = Receiver(
                    host="192.168.50.14",
                    interface="en5",
                    inventory=multi_inv,
                    socket_factory=_FakeBindSocket,
                )
                try:
                    usb_uri = r_usb.start()
                    if r_usb.bound_host != "192.168.50.14" or r_usb.interface != "en5":
                        failures.append(f"Unexpected bound target: host={r_usb.bound_host}, iface={r_usb.interface}")
                    if not usb_uri.startswith("watchref://192.168.50.14:54321/"):
                        failures.append(f"Unexpected multi-LAN URI: {usb_uri}")
                    if len(sockets_opened) != 1 or sockets_opened[0].bound != ("192.168.50.14", 0):
                        failures.append(f"Expected single bind to ('192.168.50.14', 0), got {[s.bound for s in sockets_opened]}")
                except Exception as exc:
                    failures.append(f"Explicit USB Ethernet bind failed: {exc}")
                finally:
                    r_usb.close()

                # (e) Dashboard.link() UI consent: cancel opens 0 listeners; explicit pick opens loopback listener
                ui_lan = _make_dashboard(mac)
                ui_lan.lan_inventory_provider = lambda: multi_inv
                created_receivers = []

                def _loopback_factory(candidate, inv):
                    rec = Receiver("127.0.0.1", interface=candidate.interface, inventory=inv)
                    created_receivers.append((candidate.key, rec))
                    return rec

                ui_lan.receiver_factory = _loopback_factory

                # First: dialog opens with Open disabled on placeholder -> cancel opens 0 listeners
                dialog_states = {}

                def _cancel_dialog(dlg):
                    dialog_states["initial_open_enabled"] = dlg.open_button.isEnabled()
                    dlg.accept()  # Must refuse while placeholder is selected
                    dialog_states["accepted_on_placeholder"] = (dlg._result == dlg.Accepted)
                    dlg.reject()

                mac.qt_hooks["on_dialog_exec"] = _cancel_dialog
                ui_lan.link()
                if dialog_states.get("initial_open_enabled") is not False:
                    failures.append("LanChoiceDialog enabled Open button before multi-LAN selection")
                if dialog_states.get("accepted_on_placeholder") is not False:
                    failures.append("LanChoiceDialog accepted without a selected candidate")
                if ui_lan.receiver is not None or created_receivers:
                    failures.append("Cancelled LanChoiceDialog still opened a listener")
                if "cancelled" not in ui_lan.note.lower():
                    failures.append(f"Unexpected cancel note: {ui_lan.note!r}")

                # Second: explicitly pick USB Ethernet en5 -> loopback receiver starts, URI shown then cleared
                shown_uri = []

                def _pick_usb(dlg):
                    for idx in range(dlg.selector.count()):
                        cand = dlg.selector.itemData(idx)
                        if cand is not None and cand.interface == "en5":
                            dlg.selector.setCurrentIndex(idx)
                            break
                    dialog_states["after_pick_open_enabled"] = dlg.open_button.isEnabled()
                    dlg.accept()

                def _capture_link_box(box):
                    shown_uri.append(box.informativeText())

                mac.qt_hooks["on_dialog_exec"] = _pick_usb
                mac.qt_hooks["on_msgbox_exec"] = _capture_link_box
                try:
                    ui_lan.link()
                    if dialog_states.get("after_pick_open_enabled") is not True:
                        failures.append("LanChoiceDialog kept Open disabled after selecting en5")
                    if ui_lan.receiver is None or not shown_uri or not shown_uri[0].startswith("watchref://127.0.0.1:"):
                        failures.append(f"Dashboard.link() did not open confirmed loopback receiver: shown={shown_uri}")
                    if ui_lan.link_dialog is not None:
                        failures.append("link_dialog reference not cleared after dialog close")
                    if shown_uri and any(s in ui_lan.note for s in _link_secrets(shown_uri[0])):
                        failures.append(f"Dashboard note leaked private link secret: {ui_lan.note!r}")
                    if "en5" not in ui_lan.note:
                        failures.append(f"Dashboard note did not report chosen interface en5: {ui_lan.note!r}")
                    ui_lan.unlink()
                    if ui_lan.receiver is not None or ui_lan.watch_state != "Disconnected":
                        failures.append(f"unlink() failed after multi-LAN link: {ui_lan.watch_state!r}")
                finally:
                    mac.qt_hooks["on_dialog_exec"] = None
                    mac.qt_hooks["on_msgbox_exec"] = None
                    for _, rec in created_receivers:
                        rec.close()

                _record(
                    checks,
                    "mac_v3_receiver_parity_and_multi_lan",
                    "parity_multi_lan",
                    not failures,
                    {
                        "wire_sample_vectors_matched": len(sample_vectors),
                        "non_private_hosts_rejected": rejected_hosts,
                        "usb_en5_only_candidates": [c.interface for c in usb_inv.candidates],
                        "excluded_non_lan_count": len(usb_inv.excluded),
                        "multi_lan_requires_choice": multi_inv.requires_explicit_choice,
                        "explicit_usb_bind": ("192.168.50.14", "en5"),
                        "ui_cancel_opened_listeners": 0 if not failures else len(created_receivers),
                    },
                    failures,
                )

            # 2. Pairing URI validation (unmodified Pairing.swift + Relay.start invalid URI message)
            if want("pairing_uri_validation"):
                pin = "a" * 64
                tok = "b" * 32
                probes = [
                    {"label": "valid_192_168", "uri": f"watchref://192.168.1.42:53218/{pin}/{tok}", "expectValid": True},
                    {"label": "valid_10_net", "uri": f"watchref://10.0.4.9:49152/{pin}/{tok}", "expectValid": True},
                    {"label": "valid_172_16", "uri": f"watchref://172.16.8.1:50000/{pin}/{tok}", "expectValid": True},
                    {"label": "valid_trimmed_whitespace", "uri": f"  \nwatchref://192.168.1.42:53218/{pin}/{tok}\n ", "expectValid": True},
                    {"label": "reject_loopback_in_prod", "uri": f"watchref://127.0.0.1:53218/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_public_ip", "uri": f"watchref://8.8.8.8:53218/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_link_local", "uri": f"watchref://169.254.1.1:53218/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_zero_ip", "uri": f"watchref://0.0.0.0:53218/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_172_outside_rfc1918", "uri": f"watchref://172.32.0.1:53218/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_hostname", "uri": f"watchref://macbook.local:53218/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_leading_zero_octet", "uri": f"watchref://192.168.01.2:53218/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_port_zero", "uri": f"watchref://192.168.1.42:0/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_port_overflow", "uri": f"watchref://192.168.1.42:65536/{pin}/{tok}", "expectValid": False},
                    {"label": "reject_uppercase_pin", "uri": f"watchref://192.168.1.42:53218/{'A' * 64}/{tok}", "expectValid": False},
                    {"label": "reject_truncated_pin", "uri": f"watchref://192.168.1.42:53218/{'a' * 63}/{tok}", "expectValid": False},
                    {"label": "reject_truncated_token", "uri": f"watchref://192.168.1.42:53218/{pin}/{'b' * 31}", "expectValid": False},
                    {"label": "reject_trailing_slash", "uri": f"watchref://192.168.1.42:53218/{pin}/{tok}/", "expectValid": False},
                    {"label": "reject_query_injection", "uri": f"watchref://192.168.1.42:53218/{pin}/{tok}?host=evil", "expectValid": False},
                    {"label": "reject_http_scheme", "uri": f"http://192.168.1.42:53218/{pin}/{tok}", "expectValid": False},
                ]
                results = _run_contract_swift(contract_bin, "--check-pairing", probes)
                failures = []
                for item in results:
                    if item["accepted"] != item["expectValid"]:
                        failures.append(
                            f"{item['label']}: expected accepted={item['expectValid']}, got {item['accepted']}"
                        )
                bad_uri = f"watchref://8.8.8.8:53218/{pin}/{tok}"
                phone = _RelayProcess(relay_bin)
                try:
                    bad_reply = phone.cmd("pair", bad_uri, "workout", "1.0")
                finally:
                    phone.close()
                expected_msg = "Paste a fresh pairing link from a Mac on a private IPv4 network."
                if bad_reply.get("active") is not False or bad_reply.get("status") != expected_msg:
                    failures.append(f"Relay.start invalid URI response unexpected: {bad_reply}")
                leaked = [s for s in _link_secrets(bad_uri) if s in (bad_reply.get("status") or "")]
                if leaked:
                    failures.append(f"Invalid URI status leaked secrets: {leaked}")
                _record(
                    checks,
                    "pairing_uri_validation",
                    "pairing_mistakes",
                    not failures,
                    {
                        "probes_total": len(results),
                        "valid_accepted": sum(1 for r in results if r["expectValid"] and r["accepted"]),
                        "invalid_rejected": sum(1 for r in results if not r["expectValid"] and not r["accepted"]),
                        "relay_invalid_status": bad_reply.get("status"),
                    },
                    failures,
                )

            # 3. Wrong TLS certificate pin -> fast expired classification, token never sent
            if want("wrong_tls_pin"):
                receiver = Receiver("127.0.0.1")
                failures = []
                try:
                    link = receiver.start()
                    _, port, pin, token = _parse_watchref(link)
                    wrong_pin = ("0" if pin[0] != "0" else "1") + pin[1:]
                    wrong_link = f"watchref://127.0.0.1:{port}/{wrong_pin}/{token}"
                    phone = _RelayProcess(relay_bin)
                    try:
                        res = phone.cmd("pair", wrong_link, "workout", "3.0")
                    finally:
                        phone.close()
                    if res.get("active") is not False:
                        failures.append(f"Relay stayed active after wrong TLS pin: {res}")
                    if res.get("last_failure") != "expired":
                        failures.append(f"Expected last_failure='expired', got {res.get('last_failure')!r}")
                    if "certificate" not in (res.get("status") or "").lower():
                        failures.append(f"Wrong-pin status should mention certificate: {res.get('status')!r}")
                    _check_fresh_link_and_privacy(failures, "wrong_tls_pin", res.get("status"), wrong_link)
                    if res.get("elapsed_s", 99) >= 1.5:
                        failures.append(f"Wrong TLS pin took too long: {res.get('elapsed_s')} s")
                    if receiver.status != "waiting":
                        failures.append(f"Receiver did not stay waiting after wrong pin: {receiver.status!r}")
                    if receiver.poll():
                        failures.append("Receiver queued samples on wrong pin")
                    valid_probe = _run_contract_swift(
                        contract_bin,
                        "--send-frames",
                        {"port": port, "pin": pin, "token": token, "frames": [], "sendPing": True},
                    )
                    if not (valid_probe["tlsReady"] and valid_probe["authOk"] and valid_probe["pongOk"]):
                        failures.append(f"Valid client failed after wrong-pin probe: {valid_probe}")
                finally:
                    receiver.close()
                _record(
                    checks,
                    "wrong_tls_pin",
                    "pairing_mistakes",
                    not failures,
                    {
                        "relay_status": res.get("status"),
                        "last_failure": res.get("last_failure"),
                        "elapsed_s": round(res.get("elapsed_s", 0.0), 3),
                        "subsequent_valid_pair_ok": bool(valid_probe.get("authOk")) if not failures else False,
                    },
                    failures,
                )

            # 4. Wrong bearer token -> fast expired classification
            if want("wrong_bearer_token"):
                receiver = Receiver("127.0.0.1")
                failures = []
                status_before_close = None
                try:
                    link = receiver.start()
                    _, port, pin, token = _parse_watchref(link)
                    bad_token = ("0" if token[0] != "0" else "1") + token[1:]
                    bad_link = f"watchref://127.0.0.1:{port}/{pin}/{bad_token}"
                    phone = _RelayProcess(relay_bin)
                    try:
                        res = phone.cmd("pair", bad_link, "workout", "3.0")
                    finally:
                        phone.close()
                    status_before_close = receiver.status
                    if res.get("active") is not False:
                        failures.append(f"Relay stayed active after wrong bearer token: {res}")
                    if res.get("last_failure") != "expired":
                        failures.append(f"Expected last_failure='expired', got {res.get('last_failure')!r}")
                    _check_fresh_link_and_privacy(failures, "wrong_bearer_token", res.get("status"), bad_link)
                    if res.get("elapsed_s", 99) >= 1.5:
                        failures.append(f"Wrong bearer token took too long: {res.get('elapsed_s')} s")
                    if status_before_close != "waiting":
                        failures.append(f"Receiver did not remain waiting after wrong token: {status_before_close!r}")
                    if receiver.poll():
                        failures.append("Receiver queued samples on wrong token")
                finally:
                    receiver.close()
                _record(
                    checks,
                    "wrong_bearer_token",
                    "pairing_mistakes",
                    not failures,
                    {
                        "relay_status": res.get("status"),
                        "last_failure": res.get("last_failure"),
                        "elapsed_s": round(res.get("elapsed_s", 0.0), 3),
                        "receiver_status_after_reject": status_before_close,
                    },
                    failures,
                )

            # 5. Expired / refused / reused link fast failure + fresh-link recovery
            if want("expired_refused_reused_link_recovery"):
                receiver = Receiver("127.0.0.1")
                fresh_receiver = None
                bad_srv = None
                failures = []
                obs = {}
                try:
                    link = receiver.start()
                    _, port, pin, token = _parse_watchref(link)
                    # Plaintext probe must not disturb waiting receiver
                    with socket.create_connection(("127.0.0.1", port), timeout=2) as plain:
                        plain.sendall((token + "\n").encode())
                    time.sleep(0.05)
                    if receiver.status != "waiting":
                        failures.append(f"Plaintext probe disturbed waiting receiver: {receiver.status!r}")

                    # First valid client authenticates and consumes the single-use listener
                    phone1 = _RelayProcess(relay_bin)
                    try:
                        r1 = phone1.cmd("pair", link, "workout", "3.0")
                        if not r1.get("active") or not str(r1.get("status", "")).startswith("Mac connected"):
                            failures.append(f"First valid pair failed: {r1}")
                        if not _wait_receiver_status(receiver, "connected"):
                            failures.append(f"Receiver not connected after first pair: {receiver.status!r}")
                        phone1.cmd("stop")

                        # (a) Re-pasting same link on SAME Relay -> instant local 'reused' (<0.2s)
                        reused_local = phone1.cmd("pair", link, "workout", "2.0")
                        obs["reused_local_s"] = round(reused_local.get("elapsed_s", 0.0), 3)
                        obs["reused_local_failure"] = reused_local.get("last_failure")
                        if reused_local.get("active") is not False or reused_local.get("last_failure") != "reused":
                            failures.append(f"Same-Relay reuse not classified as reused: {reused_local}")
                        if reused_local.get("elapsed_s", 99) >= 0.2:
                            failures.append(f"Local reuse reject too slow: {reused_local.get('elapsed_s')} s")
                        _check_fresh_link_and_privacy(failures, "reused_local", reused_local.get("status"), link)

                        # (b) Fresh Relay hitting already-consumed/closed port -> fast 'refused' (<1.0s, not 20s!)
                        phone2 = _RelayProcess(relay_bin)
                        try:
                            refused_res = phone2.cmd("pair", link, "workout", "3.0")
                            obs["refused_consumed_s"] = round(refused_res.get("elapsed_s", 0.0), 3)
                            obs["refused_consumed_failure"] = refused_res.get("last_failure")
                            if refused_res.get("active") is not False or refused_res.get("last_failure") != "refused":
                                failures.append(f"Consumed link did not fail fast as refused: {refused_res}")
                            if refused_res.get("elapsed_s", 99) >= 1.0:
                                failures.append(f"Consumed link refusal too slow ({refused_res.get('elapsed_s')} s; expected <1.0s)")
                            _check_fresh_link_and_privacy(failures, "refused_consumed", refused_res.get("status"), link)
                        finally:
                            phone2.close()

                        # (c) Expired pre-OK handshake drop -> fast 'expired' (<1.5s)
                        bad_srv = _BadTLSServer(mac.watch_relay._context)
                        exp_res = phone1.cmd("pair", bad_srv.pairing, "workout", "3.0")
                        obs["expired_drop_s"] = round(exp_res.get("elapsed_s", 0.0), 3)
                        obs["expired_drop_failure"] = exp_res.get("last_failure")
                        if exp_res.get("active") is not False or exp_res.get("last_failure") != "expired":
                            failures.append(f"Expired pre-OK drop not classified as expired: {exp_res}")
                        if exp_res.get("elapsed_s", 99) >= 1.5:
                            failures.append(f"Expired drop too slow: {exp_res.get('elapsed_s')} s")
                        _check_fresh_link_and_privacy(failures, "expired_drop", exp_res.get("status"), bad_srv.pairing)

                        # (d) Recovery: generate a fresh link on Mac and pair cleanly on same Relay!
                        fresh_receiver = Receiver("127.0.0.1")
                        fresh_link = fresh_receiver.start()
                        rec_res = phone1.cmd("pair", fresh_link, "workout", "4.0")
                        obs["recovery_active"] = rec_res.get("active")
                        obs["recovery_failure"] = rec_res.get("last_failure")
                        if not rec_res.get("active") or rec_res.get("last_failure") is not None:
                            failures.append(f"Recovery with fresh link failed: {rec_res}")
                        if not _wait_receiver_status(fresh_receiver, "connected"):
                            failures.append(f"Fresh receiver not connected on recovery: {fresh_receiver.status!r}")
                        phone1.cmd("make", "rec_b", "walk_rec", "begin", "0")
                        phone1.cmd("send", "rec_b")
                        time.sleep(0.02)
                        phone1.cmd("make", "rec_s", "walk_rec", "sample", "0", "71.5")
                        sr = phone1.cmd("send", "rec_s")
                        if sr.get("replies") != [1]:
                            failures.append(f"Sample rejected after fresh-link recovery: {sr}")
                        deadline = time.monotonic() + 2.0
                        rows = []
                        while time.monotonic() < deadline and not rows:
                            rows = fresh_receiver.poll()
                            time.sleep(0.01)
                        if len(rows) != 1 or rows[0][1] != 71.5:
                            failures.append(f"Expected recovered sample 71.5 BPM, got {rows}")
                    finally:
                        phone1.close()
                finally:
                    if bad_srv:
                        bad_srv.close()
                    if fresh_receiver:
                        fresh_receiver.close()
                    receiver.close()
                _record(
                    checks,
                    "expired_refused_reused_link_recovery",
                    "link_recovery",
                    not failures,
                    obs,
                    failures,
                )

            # 6. Excluded external-sensor rejection & three-way source attribution (Desk + CSV + Receiver)
            if want("excluded_external_sensor_and_source_attribution"):
                failures = []
                base_epoch = 1767323040.0
                watch_dev = {"manufacturer": "Apple Inc.", "model": "Watch", "hardware": "Watch7,1"}
                watch_dev2 = {"manufacturer": "Apple Inc.", "model": "Watch", "hardware": "Watch6,18"}
                chest_strap = {"manufacturer": "Polar Electro Oy", "model": "H10", "hardware": "1.0"}
                armband_zh = {"manufacturer": "Magene", "model": "H803", "hardware": "2.0"}
                earbuds = {"manufacturer": "Apple Inc.", "model": "Beats", "hardware": "Beats1,1"}

                csv_readings = [
                    {"label": "eligible_watch_en", "epoch": base_epoch + 5.125, "bpm": 72.5, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "eligible_watch_max", "epoch": base_epoch + 10.0, "bpm": 300.0, "bundle": "com.apple.health.watch", "product": "Watch6,18", "manual": False, "device": watch_dev2, "sensorLocation": None},
                    {"label": "excluded_ble_chest_strap", "epoch": base_epoch + 11.0, "bpm": 74.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": chest_strap, "sensorLocation": 1},
                    {"label": "excluded_ble_armband_zh", "epoch": base_epoch + 12.0, "bpm": 75.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": armband_zh, "sensorLocation": None},
                    {"label": "excluded_powerbeats_earbuds", "epoch": base_epoch + 13.0, "bpm": 76.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": earbuds, "sensorLocation": 5},
                    {"label": "excluded_non_wrist_sensor", "epoch": base_epoch + 14.0, "bpm": 77.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 1},
                    {"label": "excluded_manual", "epoch": base_epoch + 15.0, "bpm": 70.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": True, "device": watch_dev, "sensorLocation": 2},
                    {"label": "excluded_iphone", "epoch": base_epoch + 16.0, "bpm": 70.0, "bundle": "com.apple.health.phone", "product": "iPhone16,2", "manual": False, "device": None, "sensorLocation": None},
                    {"label": "excluded_shortcuts", "epoch": base_epoch + 17.0, "bpm": 70.0, "bundle": "com.apple.shortcuts", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "excluded_apple_health", "epoch": base_epoch + 18.0, "bpm": 70.0, "bundle": "com.apple.Health", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "excluded_third_party", "epoch": base_epoch + 19.0, "bpm": 70.0, "bundle": "org.example.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "excluded_zero_bpm", "epoch": base_epoch + 20.0, "bpm": 0.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "excluded_301_bpm", "epoch": base_epoch + 21.0, "bpm": 301.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "excluded_nan_bpm", "epoch": base_epoch + 22.0, "bpmSpecial": "nan", "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "unknown_missing_device", "epoch": base_epoch + 23.0, "bpm": 70.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": None, "sensorLocation": None},
                    {"label": "unknown_nil_product", "epoch": base_epoch + 24.0, "bpm": 70.0, "bundle": "com.apple.health.watch", "product": None, "manual": False, "device": watch_dev, "sensorLocation": 2},
                    {"label": "unknown_sensor_other", "epoch": base_epoch + 25.0, "bpm": 70.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 0},
                    {"label": "unknown_unverified_apple", "epoch": base_epoch + 26.0, "bpm": 70.0, "bundle": "com.apple.HeartRate", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                ]
                swift_out = _run_contract_swift(
                    contract_bin,
                    "--check-reading-and-csv",
                    {"intervalStart": base_epoch, "intervalDuration": 60.0, "readings": csv_readings},
                )
                by_label = {r["label"]: r for r in swift_out["readings"]}
                for r in csv_readings:
                    lbl = r["label"]
                    got = by_label[lbl]
                    want_kind = lbl.split("_", 1)[0]
                    if got["verdictKind"] != want_kind:
                        failures.append(f"CSV verdict mismatch on {lbl}: expected {want_kind}, got {got}")
                    if want_kind == "eligible" and not got.get("frame"):
                        failures.append(f"Eligible reading {lbl} produced no wire frame")
                    if want_kind != "eligible" and got.get("frame") is not None:
                        failures.append(f"Non-eligible reading {lbl} unexpectedly produced wire frame")
                if swift_out["excluded"] != 12 or swift_out["unknown"] != 4 or len(swift_out["rows"]) != 2:
                    failures.append(
                        f"Unexpected CSV three-way counts: rows={len(swift_out['rows'])}, "
                        f"excluded={swift_out['excluded']}, unknown={swift_out['unknown']}"
                    )
                for bad_tok in ("Polar", "Magene", "Beats", "shortcuts", "HeartRate", "Watch7,1"):
                    if any(bad_tok in line for line in swift_out["exclusionLines"]):
                        failures.append(f"Exclusion line exposed identifying metadata {bad_tok!r}: {swift_out['exclusionLines']}")

                # Live Desk Relay parity against real 63ec546 Receiver with external sensors + unknown + NSNumber(2) manual
                rec_src = Receiver("127.0.0.1")
                desk_src = _DeskProcess(desk_bin)
                desk_exclusions = None
                desk_received = []
                try:
                    link_src = rec_src.start()
                    st_p = desk_src.cmd("pair_desk", link=link_src)
                    qid_src = st_p["health"]["last_query_id"]
                    time.sleep(0.05)
                    desk_batch = [
                        {"age": 0.020, "bpm": 72.5, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device": {"name": "Alex's Apple Watch", **watch_dev}, "sensor_location": 2},
                        {"age": 0.018, "bpm": 140.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device": {"name": "Polar H10", **chest_strap}, "sensor_location": 1},
                        {"age": 0.016, "bpm": 135.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device": {"name": "迈金心率臂带", **armband_zh}},
                        {"age": 0.014, "bpm": 125.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device": {"name": "Powerbeats Pro 2", **earbuds}, "sensor_location": 5},
                        {"age": 0.012, "bpm": 80.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual_int": 2, "device": {"name": "Apple Watch", **watch_dev}},
                        {"age": 0.010, "bpm": 82.0, "bundle": "com.apple.shortcuts", "product": "Watch7,1", "device": {"name": "Apple Watch", **watch_dev}},
                        {"age": 0.008, "bpm": 76.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device_nil": True},
                        {"age": 0.006, "bpm": 78.0, "bundle": "com.apple.HeartRate", "product": "Watch7,1", "device": {"name": "Apple Watch", **watch_dev}},
                    ]
                    st_b = desk_src.cmd("deliver_batch", query_id=qid_src, samples=desk_batch)
                    desk_exclusions = st_b.get("exclusions")
                    time.sleep(0.2)
                    desk_received = rec_src.poll()
                    if len(desk_received) != 1 or desk_received[0][1] != 72.5:
                        failures.append(f"Desk leaked external/unknown reading to Mac receiver: {desk_received}")
                    if st_b.get("sent") != 1 or st_b.get("skipped") != 7:
                        failures.append(f"Unexpected Desk sent/skipped: sent={st_b.get('sent')}, skipped={st_b.get('skipped')}")
                    if not desk_exclusions or desk_exclusions["excluded"] != 5 or desk_exclusions["unknown"] != 2:
                        failures.append(f"Unexpected Desk three-way exclusions: {desk_exclusions}")
                finally:
                    desk_src.close()
                    rec_src.close()

                # Real 63ec546 Receiver drops corrupt frames cleanly
                corrupt_payloads = [
                    '{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":false}\n',
                    '{"timestamp_utc":"2026-01-02T03:04:05.125Z","bpm":301}\n',
                    '{"timestamp_utc":"2026-01-02T03:04:05Z","bpm":72.5}\n',
                    '{"timestamp":"2026-01-02T03:04:05.125Z","bpm":72.5}\n',
                ]
                dropped = 0
                for raw in corrupt_payloads:
                    rec = Receiver("127.0.0.1")
                    try:
                        link = rec.start()
                        _, port, pin, token = _parse_watchref(link)
                        _run_contract_swift(
                            contract_bin,
                            "--send-frames",
                            {"port": port, "pin": pin, "token": token, "frames": [{"raw": raw}], "sendPing": False},
                        )
                        if _wait_receiver_status(rec, "disconnected", timeout=2.0) and not rec.poll():
                            dropped += 1
                        else:
                            failures.append(f"Receiver did not disconnect cleanly on corrupt frame: {raw.strip()}")
                    finally:
                        rec.close()

                _record(
                    checks,
                    "excluded_external_sensor_and_source_attribution",
                    "source_provenance",
                    not failures,
                    {
                        "csv_eligible": len(swift_out["rows"]),
                        "csv_excluded": swift_out["excluded"],
                        "csv_unknown": swift_out["unknown"],
                        "desk_received_bpms": [b for _, b in desk_received],
                        "desk_exclusions": desk_exclusions,
                        "receiver_corrupt_frames_dropped": f"{dropped}/{len(corrupt_payloads)}",
                    },
                    failures,
                )

            # 7. Future Watch timestamp (clock skew) -> skipped cleanly by Pulse v3 Dashboard
            if want("future_clock_skew"):
                failures = []
                rec = Receiver("127.0.0.1")
                ui = _make_dashboard(mac)
                stream = _StreamClient(contract_bin)
                wire_frame = ""
                status_line = ""
                try:
                    link = rec.start()
                    _, port, pin, token = _parse_watchref(link)
                    ui.receiver = rec
                    c_res = stream.req({"cmd": "connect", "port": port, "pin": pin, "token": token})
                    if not c_res.get("ok"):
                        failures.append(f"Stream connect failed: {c_res}")
                    future_epoch = time.time() + 5.0
                    s_res = stream.req({"cmd": "send", "epoch": future_epoch, "bpm": 73.0})
                    wire_frame = (s_res.get("frame") or "").strip()
                    p_res = stream.req({"cmd": "ping"})
                    if not (s_res.get("ok") and p_res.get("ok")):
                        failures.append(f"Swift send/ping failed for future sample: {s_res}, {p_res}")
                    ui.tick()
                    status_line = ui.watch_status()
                    if "Future Watch sample skipped" not in ui.note:
                        failures.append(f"Expected future-sample skip note, got: {ui.note!r}")
                    if ui.watch_stamp is not None:
                        failures.append(f"Future sample polluted watch_stamp: {ui.watch_stamp}")
                    if ui.session.pairs:
                        failures.append("Future sample unexpectedly created a pair")
                    if status_line != "Connected · Waiting for measurement":
                        failures.append(f"Expected 'Connected · Waiting for measurement', got {status_line!r}")
                finally:
                    stream.close()
                    rec.close()
                _record(
                    checks,
                    "future_clock_skew",
                    "pairing_mistakes",
                    not failures,
                    {
                        "wire_frame": wire_frame,
                        "mac_note": ui.note,
                        "watch_status": status_line,
                        "pairs": len(ui.session.pairs),
                    },
                    failures,
                )

            # 8. First provisional comparison (Watch workout -> Relay -> 63ec546 Receiver -> Pulse v3 Dashboard)
            if want("first_provisional_comparison_workout"):
                failures = []
                rec = Receiver("127.0.0.1")
                ui = _make_dashboard(mac)
                phone = _RelayProcess(relay_bin)
                try:
                    link = rec.start()
                    ui.receiver = rec
                    ui.tick()
                    pre_pair_status = ui.watch_status()
                    if pre_pair_status != "Waiting · Waiting for measurement":
                        failures.append(f"Expected pre-pair status 'Waiting · Waiting for measurement', got {pre_pair_status!r}")

                    pair_res = phone.cmd("pair", link, "workout", "4.0")
                    if not pair_res.get("active") or not str(pair_res.get("status", "")).startswith("Mac connected"):
                        failures.append(f"Relay pair failed: {pair_res}")
                    if not _wait_receiver_status(rec, "connected"):
                        failures.append(f"Receiver status not connected: {rec.status!r}")
                    ui.tick()
                    connected_wait_status = ui.watch_status()
                    if connected_wait_status != "Connected · Waiting for measurement":
                        failures.append(f"Expected connected-waiting status, got {connected_wait_status!r}")

                    phone.cmd("make", "w_begin", "walk1", "begin", "0")
                    r_begin = phone.cmd("send", "w_begin")
                    if r_begin.get("replies") != [1]:
                        failures.append(f"Workout begin rejected: {r_begin}")
                    time.sleep(0.02)
                    s1 = phone.cmd("make", "w_s1", "walk1", "sample", "0", "72.5")
                    r_s1 = phone.cmd("send", "w_s1")
                    if r_s1.get("replies") != [1]:
                        failures.append(f"First workout sample rejected: {r_s1}")
                    tick_res = phone.cmd("tick")
                    if not tick_res.get("active"):
                        failures.append(f"Phone dropped on heartbeat tick: {tick_res}")

                    deadline = time.monotonic() + 2.0
                    while not rec._queue and time.monotonic() < deadline:
                        time.sleep(0.01)

                    sample_epoch = s1["epoch"]
                    _feed_window(ui, sample_epoch + 0.4, bpm=74.0, reading_id=1, status="accepted")
                    ui.tick()

                    post_pair_status = ui.watch_status()
                    stats = ui.session.stats()
                    history_detail, delta_text = _charts_history_detail(mac, ui)
                    if not post_pair_status.startswith("Connected   ·   Latest sample   ·   "):
                        failures.append(f"Expected fresh connected Watch status, got {post_pair_status!r}")
                    if stats[0] != 1 or abs(stats[1] - 1.5) > 1e-6 or abs(stats[2] - 1.5) > 1e-6:
                        failures.append(f"Unexpected provisional stats (expected n=1, MAE=1.5, bias=+1.5): {stats}")
                    if "Paired" not in ui.note or "Provisional" not in ui.note or not ui.note.startswith("Relay"):
                        failures.append(f"Unexpected Pulse v3 pairing note: {ui.note!r}")
                    if delta_text != "+1.5" or not history_detail.startswith("History   ") or "·   Relay" not in history_detail:
                        failures.append(f"Unexpected charts history comparison: {history_detail!r}, {delta_text!r}")

                    dup_reply = phone.cmd("send", "w_s1")
                    if dup_reply.get("skipped", 0) < 1:
                        failures.append(f"Expected duplicate ms timestamp to increment skipped: {dup_reply}")
                    time.sleep(0.02)
                    phone.cmd("make", "w_s2", "walk1", "sample", "0", "73.0")
                    phone.cmd("send", "w_s2")
                    deadline = time.monotonic() + 2.0
                    while not rec._queue and time.monotonic() < deadline:
                        time.sleep(0.01)
                    ui.tick()
                    if "Window already paired" not in ui.note or len(ui.session.pairs) != 1:
                        failures.append(f"Expected second sample in same window to return 'Window already paired', got {ui.note!r}")
                finally:
                    phone.close()
                    rec.close()
                _record(
                    checks,
                    "first_provisional_comparison_workout",
                    "provisional_comparison",
                    not failures,
                    {
                        "pre_pair_status": pre_pair_status,
                        "connected_waiting_status": connected_wait_status,
                        "fresh_paired_status": post_pair_status,
                        "stats_n_mae_bias": [stats[0], round(stats[1], 3) if stats[1] is not None else None, round(stats[2], 3) if stats[2] is not None else None],
                        "history_detail": history_detail,
                        "cam_minus_watch": delta_text,
                        "second_in_window_note": ui.note,
                    },
                    failures,
                )

            # 9. Timing boundaries (MAX_LAG=1.6s, exact end half-open, camera abstention, Pulse v3 frozen/stale invalidation)
            if want("timing_and_abstention_boundaries"):
                failures = []
                rec = Receiver("127.0.0.1")
                ui = _make_dashboard(mac)
                stream = _StreamClient(contract_bin)
                notes = []
                try:
                    link = rec.start()
                    _, port, pin, token = _parse_watchref(link)
                    ui.receiver = rec
                    c_res = stream.req({"cmd": "connect", "port": port, "pin": pin, "token": token})
                    if not c_res.get("ok"):
                        failures.append(f"Stream connect failed: {c_res}")
                    now_utc = time.time()

                    w1_end = round(now_utc - 6.0, 3)
                    w2_end = round(now_utc - 3.0, 3)
                    _feed_window(ui, w1_end, bpm=75.0, reading_id=1, status="accepted")
                    _feed_window(ui, w2_end, bpm=None, reading_id=2, status="abstained")

                    # Frozen and stale camera frames must NOT append windows and must clear live preview/bpm
                    for bad_status, rid in (("frozen", 3), ("stale", 4)):
                        _feed_window(ui, now_utc - 1.0, bpm=80.0, reading_id=rid, status=bad_status)
                        if len(ui.session.windows) != 2:
                            failures.append(f"{bad_status} frame appended a window: len={len(ui.session.windows)}")
                        if ui.image is not None or ui.result.get("bpm") is not None:
                            failures.append(f"{bad_status} frame did not clear preview/bpm: image={ui.image}, result={ui.result}")

                    frames = [
                        {"epoch": w1_end - 2.0, "bpm": 72.0},
                        {"epoch": w1_end, "bpm": 73.0},
                        {"epoch": w2_end - 0.5, "bpm": 74.0},
                        {"epoch": now_utc - 2.0, "bpm": 76.0},
                    ]
                    for frame in frames:
                        s_res = stream.req({"cmd": "send", **frame})
                        p_res = stream.req({"cmd": "ping"})
                        if not (s_res.get("ok") and p_res.get("ok")):
                            failures.append(f"Swift boundary frame send/ping failed: {s_res}, {p_res}")
                        ui.tick()
                        notes.append(ui.note)

                    expected_substrings = [
                        "Outside timing tolerance",
                        "Outside timing tolerance",
                        "Camera abstained",
                        "No matching camera window",
                    ]
                    for idx, (note, want_sub) in enumerate(zip(notes, expected_substrings)):
                        if want_sub not in note:
                            failures.append(f"Boundary frame {idx}: expected {want_sub!r} in {note!r}")
                    if len(ui.session.pairs) != 0:
                        failures.append(f"Boundary frames unexpectedly paired: {len(ui.session.pairs)}")
                    if len(ui.session.overlap) != 1:
                        failures.append(f"Expected exactly 1 overlap (abstained window), got {len(ui.session.overlap)}")
                finally:
                    stream.close()
                    rec.close()
                _record(
                    checks,
                    "timing_and_abstention_boundaries",
                    "provisional_comparison",
                    not failures,
                    {
                        "windows_after_frozen_stale": len(ui.session.windows),
                        "boundary_notes": notes,
                        "pairs": len(ui.session.pairs),
                        "overlaps": len(ui.session.overlap),
                    },
                    failures,
                )

            # 10. Stale freshness display & historical separation (>15s aging + delayed Desk Health sync)
            if want("stale_freshness_and_historical_match"):
                failures = []
                rec = Receiver("127.0.0.1")
                ui = _make_dashboard(mac)
                stream = _StreamClient(contract_bin)
                stale_match_status = stale_match_note = stale_miss_note = ""
                fresh_before_aging = stale_after_aging = ""
                try:
                    link = rec.start()
                    _, port, pin, token = _parse_watchref(link)
                    ui.receiver = rec
                    c_res = stream.req({"cmd": "connect", "port": port, "pin": pin, "token": token})
                    if not c_res.get("ok"):
                        failures.append(f"Stream connect failed: {c_res}")
                    now_utc = time.time()

                    hist_end = round(now_utc - 44.5, 3)
                    _feed_window(ui, hist_end, bpm=71.0, reading_id=1, status="accepted")

                    delayed_match_ts = round(hist_end - 0.5, 3)
                    s1 = stream.req({"cmd": "send", "epoch": delayed_match_ts, "bpm": 68.0})
                    p1 = stream.req({"cmd": "ping"})
                    if not (s1.get("ok") and p1.get("ok")):
                        failures.append(f"Delayed match send failed: {s1}, {p1}")
                    ui.tick()
                    stale_match_status = ui.watch_status()
                    stale_match_note = ui.note
                    if "Connected   ·   Stale   ·   " not in stale_match_status:
                        failures.append(f"Expected 'Connected · Stale' for 45 s sample, got {stale_match_status!r}")
                    if "Historical pair" not in stale_match_note or "Provisional" not in stale_match_note:
                        failures.append(f"Expected 'Historical pair · Provisional' note, got {stale_match_note!r}")
                    if ui.session.stats() != (1, 3.0, 3.0):
                        failures.append(f"Unexpected historical pair stats: {ui.session.stats()}")

                    delayed_miss_ts = round(now_utc - 30.0, 3)
                    s2 = stream.req({"cmd": "send", "epoch": delayed_miss_ts, "bpm": 69.0})
                    p2 = stream.req({"cmd": "ping"})
                    if not (s2.get("ok") and p2.get("ok")):
                        failures.append(f"Delayed miss send failed: {s2}, {p2}")
                    ui.tick()
                    stale_miss_note = ui.note
                    if "Delayed sample skipped" not in stale_miss_note:
                        failures.append(f"Expected 'Delayed sample skipped' note, got {stale_miss_note!r}")

                    fresh_ts = round(time.time() - 2.0, 3)
                    s3 = stream.req({"cmd": "send", "epoch": fresh_ts, "bpm": 72.0})
                    p3 = stream.req({"cmd": "ping"})
                    if not (s3.get("ok") and p3.get("ok")):
                        failures.append(f"Fresh sample send failed: {s3}, {p3}")
                    ui.tick()
                    fresh_before_aging = ui.watch_status()
                    real_time_fn = mac.app.time.time
                    try:
                        mac.app.time.time = lambda: real_time_fn() + 16.0
                        stale_after_aging = ui.watch_status()
                    finally:
                        mac.app.time.time = real_time_fn
                    if not fresh_before_aging.startswith("Connected   ·   Latest sample   ·   "):
                        failures.append(f"Expected 'Connected · Latest sample' at 2 s age, got {fresh_before_aging!r}")
                    if not stale_after_aging.startswith("Connected   ·   Stale   ·   "):
                        failures.append(f"Expected 'Connected · Stale' after +16 s aging, got {stale_after_aging!r}")
                finally:
                    stream.close()
                    rec.close()
                _record(
                    checks,
                    "stale_freshness_and_historical_match",
                    "stale_display",
                    not failures,
                    {
                        "delayed_match_status": stale_match_status,
                        "delayed_match_note": stale_match_note,
                        "delayed_miss_note": stale_miss_note,
                        "fresh_at_2s": fresh_before_aging,
                        "aged_at_18s": stale_after_aging,
                    },
                    failures,
                )

            # 11. Post-stop CSV fallback (real Swift Preview.csv with 69dcbce HKDevice -> Pulse v3 Session.load + 0o600 export)
            if want("csv_fallback_and_private_export"):
                failures = []
                base = 1767323040.0
                watch_dev = {"manufacturer": "Apple Inc.", "model": "Watch", "hardware": "Watch7,1"}
                chest_dev = {"manufacturer": "Polar Electro Oy", "model": "H10", "hardware": "1.0"}
                csv_req = {
                    "intervalStart": base,
                    "intervalDuration": 60.0,
                    "readings": [
                        {"label": "r1", "epoch": base + 5.125, "bpm": 72.5, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                        {"label": "r2", "epoch": base + 5.750, "bpm": 73.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                        {"label": "r3", "epoch": base + 25.500, "bpm": 75.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": watch_dev, "sensorLocation": 2},
                        {"label": "ble_skip", "epoch": base + 25.700, "bpm": 140.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": chest_dev, "sensorLocation": 1},
                        {"label": "unknown_skip", "epoch": base + 25.800, "bpm": 88.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False, "device": None, "sensorLocation": None},
                        {"label": "manual_skip", "epoch": base + 25.900, "bpm": 99.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": True, "device": watch_dev, "sensorLocation": 2},
                    ],
                }
                swift_csv = _run_contract_swift(contract_bin, "--check-reading-and-csv", csv_req)
                csv_text = swift_csv.get("csv")
                mode = None
                matched = skipped = 0
                if not csv_text or not csv_text.startswith("timestamp_utc,bpm\n"):
                    failures.append(f"Unexpected Swift Preview.csv output: {csv_text!r}")
                elif swift_csv["excluded"] != 2 or swift_csv["unknown"] != 1:
                    failures.append(f"Expected CSV excluded=2, unknown=1, got {swift_csv}")
                else:
                    csv_path = work / "watch-reference.csv"
                    csv_path.write_text(csv_text, encoding="utf-8", newline="")
                    sess = Session()
                    sess.append({"window_start": base - 14.0, "window_end": base + 6.0, "bpm": 74.0, "status": "accepted"}, 0.0)
                    sess.append({"window_start": base + 6.0, "window_end": base + 26.0, "bpm": 76.0, "status": "accepted"}, 0.0)
                    try:
                        matched, skipped = sess.load(str(csv_path))
                    except Exception as exc:
                        failures.append(f"Pulse v3 Session.load failed on real Swift CSV: {exc}")
                    if (matched, skipped) != (2, 1):
                        failures.append(f"Expected (matched=2, skipped=1), got {(matched, skipped)}")
                    elif [p.watch for p in sorted(sess.pairs, key=lambda w: w.end)] != [73.0, 75.0]:
                        failures.append(f"CSV did not prefer closest-to-end sample: {[p.watch for p in sess.pairs]}")

                    export_path = work / "pulse-pairs.csv"
                    try:
                        sess.export(str(export_path))
                        mode = os.stat(export_path).st_mode & 0o777
                        if mode != 0o600:
                            failures.append(f"Export file permissions {oct(mode)} != 0o600")
                        lines = export_path.read_text(encoding="utf-8").splitlines()
                        expected_export_header = (
                            "window_start_utc,window_end_utc,timestamp_utc,"
                            "camera_bpm,watch_bpm,camera_minus_watch_bpm,source,provisional_because"
                        )
                        if not lines or lines[0] != expected_export_header:
                            failures.append(f"Unexpected export header: {lines[:1]}")
                        if len(lines) != 3:
                            failures.append(f"Expected 3 export lines (header + 2 pairs), got {len(lines)}")
                        elif any("Watch clock not checked against this Mac" not in row for row in lines[1:]):
                            failures.append(f"Export rows missing Pulse v3 provisional_because text: {lines[1:]}")
                    except Exception as exc:
                        failures.append(f"Session.export failed: {exc}")
                _record(
                    checks,
                    "csv_fallback_and_private_export",
                    "csv_fallback",
                    not failures,
                    {
                        "swift_csv_rows": swift_csv.get("rows"),
                        "swift_csv_excluded_unknown": [swift_csv.get("excluded"), swift_csv.get("unknown")],
                        "matched_skipped": [matched, skipped] if csv_text and csv_text.startswith("timestamp_utc,bpm\n") else None,
                        "export_mode": oct(mode) if mode is not None else None,
                    },
                    failures,
                )

            # 12. CSV preview cancellation, CoreTransferable revocation, and hidden exclusions (0 temp files)
            if want("csv_preview_cancellation_and_revocation"):
                failures = []
                obs = {}
                csv_tmp = work / "csv_isolated_tmp"
                csv_tmp.mkdir(exist_ok=True)
                desk_csv = _DeskProcess(desk_bin, tmpdir=csv_tmp)
                base = 1767323040.0
                watch_dev = {"name": "Apple Watch", "manufacturer": "Apple Inc.", "model": "Watch", "hardware": "Watch7,1"}
                chest_dev = {"name": "Polar H10", "manufacturer": "Polar Electro Oy", "model": "H10", "hardware": "1.0"}
                try:
                    desk_csv.cmd("reset_health")
                    mixed_samples = [
                        {"epoch": base + 5.0, "bpm": 72.5, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device": watch_dev, "sensor_location": 2},
                        {"epoch": base + 10.0, "bpm": 145.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device": chest_dev, "sensor_location": 1},
                        {"epoch": base + 12.0, "bpm": 76.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "device_nil": True},
                    ]

                    # (a) Undisturbed load + CoreTransferable export -> exact CSV, 0 temp files
                    desk_csv.cmd("csv_configure", hold=False, samples=mixed_samples)
                    st1 = desk_csv.cmd("csv_load", start=base, duration=60.0, capture_handle="h1")
                    exp1 = desk_csv.cmd("csv_export", handle="h1")
                    obs["undisturbed_exported"] = exp1.get("exported")
                    obs["undisturbed_exclusions"] = st1.get("csv_exclusions")
                    if not exp1.get("exported") or exp1.get("csv") != "timestamp_utc,bpm\n2026-01-02T03:04:05.000Z,72.5\n":
                        failures.append(f"Undisturbed CSVFile export mismatch: {exp1}")
                    if not st1.get("csv_exclusions") or st1["csv_exclusions"]["excluded"] != 1 or st1["csv_exclusions"]["unknown"] != 1:
                        failures.append(f"Unexpected CSV exclusions: {st1.get('csv_exclusions')}")

                    # (b) Backgrounding clears preview, hides old exclusions, and revokes h1
                    st_bg = desk_csv.cmd("csv_background")
                    exp_bg = desk_csv.cmd("csv_export", handle="h1")
                    if st_bg["csv_has_preview"] or st_bg["csv_exclusions"] is not None or exp_bg.get("exported"):
                        failures.append(f"Background did not clear preview/exclusions or revoke CSVFile: st={st_bg}, exp={exp_bg}")

                    # (c) Stop reading during delayed query drops late completion
                    desk_csv.cmd("csv_configure", hold=True, samples=mixed_samples)
                    st_load = desk_csv.cmd("csv_load", start=base, duration=60.0, wait_ms=40)
                    pending_ids = st_load["health"]["pending_one_shots"]
                    if not st_load["csv_loading"] or not pending_ids:
                        failures.append(f"Delayed CSV load did not stay pending: {st_load}")
                    st_stop = desk_csv.cmd("csv_stop")
                    st_late = desk_csv.cmd("csv_resolve", id=pending_ids[-1])
                    if st_stop["csv_loading"] or st_late["csv_has_preview"] or st_late["csv_exclusions"] is not None:
                        failures.append(f"Cancelled CSV query leaked preview/exclusions on late completion: {st_late}")

                    # (d) Live relay activation clears active preview/exclusions and revokes handle
                    desk_csv.cmd("csv_configure", hold=False, samples=mixed_samples)
                    desk_csv.cmd("csv_load", start=base, duration=60.0, capture_handle="h2")
                    st_rel = desk_csv.cmd("csv_set_relay_active", active=True)
                    exp_rel = desk_csv.cmd("csv_export", handle="h2")
                    if st_rel["csv_has_preview"] or st_rel["csv_exclusions"] is not None or exp_rel.get("exported"):
                        failures.append(f"Relay activation did not clear/revoke CSV preview: st={st_rel}, exp={exp_rel}")
                    desk_csv.cmd("csv_set_relay_active", active=False)

                    # (e) Interval change clears preview/exclusions and revokes handle
                    desk_csv.cmd("csv_load", start=base, duration=60.0, capture_handle="h3")
                    st_min = desk_csv.cmd("csv_select_minutes", minutes=15)
                    exp_min = desk_csv.cmd("csv_export", handle="h3")
                    if st_min["csv_minutes"] != 15 or st_min["csv_has_preview"] or st_min["csv_exclusions"] is not None or exp_min.get("exported"):
                        failures.append(f"Interval change did not clear/revoke CSV preview: st={st_min}, exp={exp_min}")

                    # (f) Silent permission loss (empty HealthKit result) clears prior rows and revokes prior handle
                    desk_csv.cmd("csv_load", start=base, duration=60.0, capture_handle="h4")
                    desk_csv.cmd("csv_configure", hold=False, samples=[])
                    st_empty = desk_csv.cmd("csv_load", start=base, duration=60.0)
                    exp_old = desk_csv.cmd("csv_export", handle="h4")
                    if st_empty["csv_rows"] != [] or st_empty["csv_has_share_file"] or exp_old.get("exported"):
                        failures.append(f"Silent permission loss did not revoke prior CSV handle: st={st_empty}, exp={exp_old}")

                    leftover = [str(p.relative_to(csv_tmp)) for p in csv_tmp.rglob("*") if p.is_file()]
                    obs["temp_files_created"] = len(leftover)
                    if leftover:
                        failures.append(f"CSV preview/export wrote temporary files to TMPDIR: {leftover}")
                finally:
                    desk_csv.close()
                _record(
                    checks,
                    "csv_preview_cancellation_and_revocation",
                    "csv_cancellation",
                    not failures,
                    obs,
                    failures,
                )

            # 13. Clean teardown, history retention, Reset, and Pulse v3 final window close
            if want("clean_teardown_and_history_retention"):
                failures = []
                rec = Receiver("127.0.0.1")
                ui = _make_dashboard(mac)
                phone = _RelayProcess(relay_bin)
                try:
                    link = rec.start()
                    ui.receiver = rec
                    pair_res = phone.cmd("pair", link, "workout", "4.0")
                    if not pair_res.get("active"):
                        failures.append(f"Teardown pair failed: {pair_res}")
                    phone.cmd("make", "t_begin", "w_end", "begin", "0")
                    phone.cmd("send", "t_begin")
                    time.sleep(0.02)
                    s = phone.cmd("make", "t_s1", "w_end", "sample", "0", "70.0")
                    phone.cmd("send", "t_s1")
                    deadline = time.monotonic() + 2.0
                    while not rec._queue and time.monotonic() < deadline:
                        time.sleep(0.01)
                    _feed_window(ui, s["epoch"] + 0.3, bpm=71.0, reading_id=1, status="accepted")
                    ui.tick()
                    if len(ui.session.pairs) != 1:
                        failures.append(f"Expected 1 pair before teardown, got {len(ui.session.pairs)}")

                    phone.cmd("make", "t_stop", "w_end", "end", "0")
                    end_res = phone.cmd("send", "t_stop")
                    if end_res.get("active") is not False or end_res.get("status") != "Watch workout ended.":
                        failures.append(f"Relay did not stop cleanly on Watch end: {end_res}")
                    if not _wait_receiver_status(rec, "disconnected", timeout=2.0):
                        failures.append(f"Receiver did not transition to disconnected: {rec.status!r}")
                    ui.tick()
                    if ui.receiver is not None or ui.watch_state != "Disconnected":
                        failures.append(f"Mac did not unlink cleanly: receiver={ui.receiver}, watch_state={ui.watch_state!r}")
                    if len(ui.session.pairs) != 1:
                        failures.append("Disconnect unexpectedly erased historical pairs before export")

                    ui.reset()
                    if ui.watch_state != "Offline" or ui.watch_stamp is not None or ui.session.pairs or ui.session.windows:
                        failures.append(
                            f"Reset left residual state: watch_state={ui.watch_state!r}, "
                            f"watch_stamp={ui.watch_stamp}, pairs={len(ui.session.pairs)}, windows={len(ui.session.windows)}"
                        )

                    # Verify Pulse v3 db59867 final closeEvent behavior
                    ev = _CloseEvent()
                    ui.closeEvent(ev)
                    if not ev.accepted or not getattr(ui, "_closed", False):
                        failures.append("Pulse v3 closeEvent did not finalize Dashboard._closed")
                finally:
                    phone.close()
                    rec.close()
                _record(
                    checks,
                    "clean_teardown_and_history_retention",
                    "teardown",
                    not failures,
                    {
                        "relay_end_status": end_res.get("status"),
                        "mac_state_after_unlink": "Disconnected" if not failures else ui.watch_state,
                        "history_retained_until_reset": not failures,
                        "pulse_v3_close_final": getattr(ui, "_closed", False),
                    },
                    failures,
                )

            # 14. Desk-mode cancellation after rapid stop and past 20 s heartbeat timeout (before tick)
            if want("desk_cancellation_stop_and_timeout"):
                failures = []
                obs = {}
                desk = _DeskProcess(desk_bin)
                try:
                    # (a) Rapid desk start -> stop before auth Task runs
                    dummy_link = f"watchref://127.0.0.1:53218/{'a' * 64}/{'b' * 32}"
                    st_auth = desk.cmd("rapid_start_stop_auth", link=dummy_link)
                    auth_after_stop = st_auth["health"]["auth_requests"]
                    obs["auth_requests_after_rapid_stop"] = auth_after_stop
                    if auth_after_stop != 0 or st_auth.get("active"):
                        failures.append(
                            f"Rapid start->stop invoked requestAuthorization {auth_after_stop} time(s) after stop"
                        )

                    # (b) Rapid desk stop immediately on OK\n before anchored query Task runs
                    rec_b = Receiver("127.0.0.1")
                    try:
                        link_b = rec_b.start()
                        st_ok = desk.cmd("rapid_stop_on_ok", link=link_b)
                        query_after_stop = st_ok["health"]["query_starts"]
                        obs["query_starts_after_stop_on_ok"] = query_after_stop
                        if query_after_stop != 0 or st_ok.get("active") or rec_b.poll():
                            failures.append(
                                f"Rapid stop on OK still started {query_after_stop} HealthKit query(s) after stop"
                            )
                    finally:
                        rec_b.close()

                    # (c) Desk provisional comparison + external-sensor exclusion + post-stop cancellation
                    rec_c = Receiver("127.0.0.1")
                    ui_c = _make_dashboard(mac)
                    try:
                        link_c = rec_c.start()
                        ui_c.receiver = rec_c
                        st_pair = desk.cmd("pair_desk", link=link_c)
                        qid_c = st_pair["health"]["last_query_id"]
                        if not st_pair.get("active") or st_pair["health"]["query_starts"] != 1:
                            failures.append(f"Desk pairing failed before cancellation check: {st_pair}")
                        time.sleep(0.05)
                        d1 = desk.cmd("deliver", query_id=qid_c, age=0.01, bpm=72.5)
                        # Deliver an external BLE chest strap -> must be excluded and never sent
                        desk.cmd(
                            "deliver",
                            query_id=qid_c,
                            age=0.005,
                            bpm=155.0,
                            device={"name": "Polar H10", "manufacturer": "Polar Electro Oy", "model": "H10", "hardware": "1.0"},
                            sensor_location=1,
                        )
                        deadline = time.monotonic() + 2.0
                        while not rec_c._queue and time.monotonic() < deadline:
                            time.sleep(0.01)
                        _feed_window(ui_c, d1["epoch"] + 0.4, bpm=74.0, reading_id=1, status="accepted")
                        ui_c.tick()
                        obs["desk_provisional_stats"] = list(ui_c.session.stats())
                        if ui_c.session.stats() != (1, 1.5, 1.5):
                            failures.append(f"Desk provisional comparison unexpected: {ui_c.session.stats()}")
                        desk.cmd("stop")
                        desk.cmd("deliver", query_id=qid_c, age=0.01, bpm=95.0)
                        time.sleep(0.15)
                        leaked_stop = rec_c.poll()
                        obs["post_stop_leaked_readings"] = len(leaked_stop)
                        if leaked_stop:
                            failures.append(f"Desk leaked {len(leaked_stop)} reading(s) after stop")
                    finally:
                        rec_c.close()

                    # (d) Asymmetric PONG loss past 20 s heartbeat timeout, HealthKit batch arrives BEFORE tick()
                    rec_d = Receiver("127.0.0.1")
                    proxy_d = None
                    try:
                        link_d = rec_d.start()
                        proxy_d = _LoopbackProxy(link_d)
                        st_d = desk.cmd("pair_desk", link=proxy_d.pairing)
                        qid_d = st_d["health"]["last_query_id"]
                        if not st_d.get("active") or st_d["health"]["query_starts"] != 1:
                            failures.append(f"Desk timeout setup failed to pair: {st_d}")
                        proxy_d.set_drop_to_phone(True)
                        t0 = time.monotonic()
                        for _ in range(4):
                            time.sleep(4.0)
                            st_t = desk.cmd("tick")
                            if not st_t.get("active"):
                                failures.append(f"Desk dropped prematurely before 20 s timeout: {st_t}")
                                break
                        rem = 20.6 - (time.monotonic() - t0)
                        if rem > 0:
                            time.sleep(rem)
                        st_late = desk.cmd("deliver", query_id=qid_d, age=0.01, bpm=84.0)
                        time.sleep(0.3)
                        leaked_timeout = rec_d.poll()
                        obs["timeout_elapsed_s"] = round(time.monotonic() - t0, 1)
                        obs["post_timeout_relay_active"] = st_late.get("active")
                        obs["post_timeout_relay_status"] = st_late.get("status")
                        obs["post_timeout_relay_sent"] = st_late.get("sent")
                        obs["post_timeout_leaked_readings"] = len(leaked_timeout)
                        if st_late.get("active") is not False:
                            failures.append(f"Post-timeout desk batch left Relay active (status={st_late.get('status')!r})")
                        if st_late.get("sent") != 0 or leaked_timeout:
                            failures.append(
                                f"Post-timeout desk batch leaked {len(leaked_timeout)} reading(s) (sent={st_late.get('sent')})"
                            )
                    finally:
                        if proxy_d:
                            proxy_d.close()
                        rec_d.close()
                finally:
                    desk.close()
                _record(
                    checks,
                    "desk_cancellation_stop_and_timeout",
                    "desk_cancellation",
                    not failures,
                    obs,
                    failures,
                )

    failed_count = sum(1 for c in checks if not c["ok"])
    return {
        "ok": failed_count == 0 and len(checks) > 0,
        "exit_code": 0 if (failed_count == 0 and len(checks) > 0) else 1,
        "watch_ref": watch_ref,
        "watch_commit": host_info.get("watch_commit"),
        "mac_ref": mac_ref,
        "mac_commit": host_info.get("mac_commit"),
        "mac_lan_ref": mac_lan_ref,
        "mac_lan_commit": host_info.get("mac_lan_commit"),
        "root": str(root),
        "host": host_info,
        "provenance": provenance,
        "prerequisites_missing": [],
        "checks": checks,
        "diagnostics_guide": DIAGNOSTICS_GUIDE,
    }


def format_report(result, show_guide=False):
    lines = []
    mac_commit = (result.get("mac_commit") or result.get("mac_ref") or "")[:12]
    mac_lan_commit = (result.get("mac_lan_commit") or result.get("mac_lan_ref") or "")[:12]
    watch_label = (result.get("watch_commit") or result.get("watch_ref") or "worktree")[:12]
    if not result.get("watch_ref"):
        watch_label = f"worktree@{watch_label}"
    host = result.get("host", {})
    lines.append(
        f"Pulse v3 ({mac_commit}+{mac_lan_commit}) × WatchReference ({watch_label}) offline pairing rehearsal  "
        f"[loopback only · synthetic fixtures · read-only]"
    )
    lines.append(
        f"  Python {host.get('python')}  ·  cryptography {host.get('cryptography') or 'MISSING'}  ·  "
        f"{host.get('swiftc') or 'swiftc MISSING'}"
    )
    prov = result.get("provenance")
    if prov:
        relay_sha = (prov.get("watch_files_sha256") or {}).get("watch_reference/Relay.swift", "")[:12]
        mac_relay_sha = (prov.get("mac_files_sha256") or {}).get("mac_app/watch_relay.py", "")[:12]
        mac_lan_sha = (prov.get("mac_files_sha256") or {}).get("mac_app/lan.py", "")[:12]
        lines.append(
            f"  Provenance: watch={prov.get('watch_source')} ({str(prov.get('watch_commit') or '')[:12]}, Relay.swift={relay_sha})  ·  "
            f"mac={prov.get('mac_source')} (watch_relay.py={mac_relay_sha}, lan.py={mac_lan_sha})"
        )

    missing = result.get("prerequisites_missing") or []
    if missing:
        lines.append("Status: BLOCKED (exit 2 — host prerequisite missing)")
        for item in missing:
            lines.append(f"  [BLOCKED] {item['dependency']}: {item['detail']}")
            lines.append(f"            Next step: {item['action']}")
        return "\n".join(lines)

    checks = result.get("checks", [])
    passed = sum(1 for c in checks if c["ok"])
    failed = len(checks) - passed
    lines.append(f"Summary: {passed}/{len(checks)} scenarios passed, {failed} failed")
    for chk in checks:
        tag = "PASS" if chk["ok"] else "FAIL"
        lines.append(f"  [{tag}] {chk['id']} ({chk['category']})")
        if not chk["ok"]:
            for err in chk["failures"]:
                lines.append(f"         defect: {err}")
            stderr = (chk.get("observed") or {}).get("stderr")
            if stderr:
                first_err = stderr.splitlines()[0]
                lines.append(f"         stderr: {first_err}")
            lines.append(f"         action: {chk['diagnostic']}")

    if show_guide or failed:
        lines.append("")
        lines.append("First-installation diagnostics guide:")
        for item in result.get("diagnostics_guide", []):
            lines.append(f"  - {item['symptom']}")
            lines.append(f"    Cause:  {item['cause']}")
            lines.append(f"    Action: {item['action']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="One-command offline rehearsal of Pulse v3 + multi-LAN (63ec546 atop db59867) × WatchReference."
    )
    parser.add_argument(
        "--root",
        default=str(pathlib.Path(__file__).resolve().parent),
        help="Path to watch_reference directory (default: script directory)",
    )
    parser.add_argument(
        "--mac-ref",
        default=DEFAULT_MAC_REF,
        help=f"Git ref for Pulse v3 base mac_app sources (default: {DEFAULT_MAC_REF})",
    )
    parser.add_argument(
        "--mac-lan-ref",
        default=DEFAULT_MAC_LAN_REF,
        help=f"Git ref for multi-LAN receiver overlay (default: {DEFAULT_MAC_LAN_REF})",
    )
    parser.add_argument(
        "--watch-ref",
        default=None,
        help="Optional Git ref for WatchReference sources; defaults to --root worktree",
    )
    parser.add_argument(
        "--only",
        default="",
        help="Run only scenarios whose ID contains this substring",
    )
    parser.add_argument(
        "--guide",
        action="store_true",
        help="Include the first-installation troubleshooting guide in text output",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit full machine-readable JSON report",
    )
    args = parser.parse_args(argv)
    result = run_rehearsal(
        root=args.root,
        mac_ref=args.mac_ref,
        mac_lan_ref=args.mac_lan_ref,
        watch_ref=args.watch_ref,
        only=args.only,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_report(result, show_guide=args.guide))
    return result["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
