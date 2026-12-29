#!/usr/bin/env python3
"""One-command offline rehearsal of the Mac v2 (77ecb4a) and WatchReference pairing contract.

Exercises synthetic fixtures, unmodified WatchReference Swift encoding/validation/relay
code, and the exact Mac v2 Python receiver, session matcher, and dashboard freshness
logic extracted from git ref 77ecb4a in an isolated temporary directory over loopback
(127.0.0.1) only.

Makes no network requests outside 127.0.0.1, opens no cameras, touches no participant
files or real keys, and modifies no repository files.

Exit codes:
  0  All pairing contract checks passed.
  1  One or more contract checks failed (contract defect or drift).
  2  Host prerequisite missing (cryptography>=42, swiftc, or git ref unavailable).
"""

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import pathlib
import platform
import re
import select
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.parse

DEFAULT_MAC_REF = "77ecb4a"
MAC_APP_FILES = (
    "__init__.py",
    "watch_relay.py",
    "session.py",
    "app.py",
    "charts.py",
)
SWIFT_PHONE_FILES = (
    "Reference.swift",
    "HealthReader.swift",
    "Relay.swift",
    "WorkoutWire.swift",
    "PhoneBridge.swift",
)
WATCH_EXTRACT_FILES = (*SWIFT_PHONE_FILES, "Pairing.swift", "watch_relay.py")

# Actionable first-installation troubleshooting reference keyed by symptom / contract check.
DIAGNOSTICS_GUIDE = [
    {
        "id": "lan_interface_limit",
        "symptom": "Mac shows 'No private LAN available. Use manual entry or CSV.'",
        "cause": "Mac v2 watch_relay._address() checks only en0, en1, en2 for RFC1918 IPv4.",
        "action": "Connect Mac and iPhone to the same private Wi-Fi (10/8, 172.16-31/12, or 192.168/16) on en0-en2; if using a USB-C Ethernet dongle on en3+, enable Wi-Fi on the same LAN or use post-stop CSV import.",
    },
    {
        "id": "invalid_pairing_uri",
        "symptom": "iPhone shows 'Paste a fresh pairing link from a Mac on a private IPv4 network.'",
        "cause": "Link was truncated, uppercased, non-private IP, hostname, port 0/invalid, or had trailing slash/query.",
        "action": "Copy the full lowercase watchref://<private-ipv4>:<port>/<64-hex-pin>/<32-hex-token> string via Universal Clipboard and paste within 2 minutes; overwrite clipboard afterward.",
    },
    {
        "id": "wrong_tls_pin",
        "symptom": "iPhone shows 'Connection failed. Pair again.' immediately after pasting.",
        "cause": "Leaf certificate SHA-256 pin mismatch (stale link from a prior Mac Link iPhone session, or wrong host).",
        "action": "Cancel old link, click Link iPhone in Mac v2 to generate a fresh ephemeral cert+pin, and paste the new link. Bearer token is never sent on pin failure.",
    },
    {
        "id": "wrong_bearer_token",
        "symptom": "iPhone shows 'Disconnected. Pair again.' right after connecting.",
        "cause": "TLS pin matched, but the 32-hex bearer token was altered or truncated before authentication.",
        "action": "Re-copy the complete pairing link from the active Mac dialog without manual edits.",
    },
    {
        "id": "reused_or_closed_port",
        "symptom": "iPhone stays on 'Connecting securely…' for ~20 s then shows 'Connection timed out. Pair again.'",
        "cause": "Single-use link was already consumed, expired (>120 s), wrong port, Mac firewall blocked incoming TLS, or iOS Local Network permission was denied. NWConnection enters .waiting(ECONNREFUSED) until the 20 s tick timeout.",
        "action": "Confirm Mac Link iPhone dialog is still open (single-use, 120 s TTL), allow macOS Firewall and iPhone Local Network access, and generate a fresh link.",
    },
    {
        "id": "clock_skew_future",
        "symptom": "Mac shows 'Future Watch sample skipped. Check device clocks.' and Watch stays 'Waiting for measurement'.",
        "cause": "Watch/iPhone UTC clock is ahead of the Mac clock.",
        "action": "Enable Set Automatically (NTP) on Mac, iPhone, and Apple Watch, then start a fresh session.",
    },
    {
        "id": "stale_watch_display",
        "symptom": "Mac Watch line shows 'Connected · Stale · N s ago' or note says 'Historical pair' / 'Delayed sample skipped'.",
        "cause": "Sample is >15 s old (normal for sparse Desk Health sync or post-outage delivery). Mac v2 intentionally separates connection state from sample freshness.",
        "action": "For live desk sync, keep iPhone unlocked and wait or use post-stop CSV import; for dense live samples during an actual indoor walk, use Watch workout mode.",
    },
    {
        "id": "no_provisional_match",
        "symptom": "Watch sample arrives ('Connected · Latest sample') but History shows 'No matched reference'.",
        "cause": "Camera is still in its 20 s warmup, camera abstained/froze on that window, or sample did not fall within 1.6 s before an accepted window end.",
        "action": "Wait for an accepted 20 s camera window (steady light, one face centered, non-frozen camera), or import delayed Watch CSV after Stop.",
    },
    {
        "id": "desk_cancellation",
        "symptom": "Desk session leaks readings after Stop or past the 20 s heartbeat timeout, or calls HealthKit after consent withdrawal.",
        "cause": "Pre-1b9a41d Relay.swift lacked Task.isCancelled guards before requestAuthorization / query.results and lacked an in-loop <20 s lastResponse check.",
        "action": "Use WatchReference 1b9a41d or later (commit c39ae1c+ desk cancellation guards) before physical-device installation.",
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

struct ReadingSpec: Decodable {
    let label: String
    let epoch: Double
    let bpm: Double?
    let bpmSpecial: String?
    let bundle: String
    let product: String?
    let manual: Bool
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
    let frame: String?
}

struct ReadingCheckResponse: Encodable {
    let readings: [ReadingResult]
    let rows: [String]
    let unverified: Int
    let excluded: Int
    let longestGap: Double
    let csv: String?
}

struct SendFrameItem: Decodable {
    let epoch: Double?
    let bpm: Double?
    let bundle: String?
    let product: String?
    let manual: Bool?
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
            manual: spec.manual
        )
        built.append(r)
        let frameStr = r.frame.map { String(decoding: $0, as: UTF8.self) }
        results.append(ReadingResult(label: spec.label, valid: r.valid, isWatch: r.isWatch, frame: frameStr))
    }
    let interval = DateInterval(start: Date(timeIntervalSince1970: req.intervalStart), duration: req.intervalDuration)
    let preview = Preview(interval: interval, readings: built)
    let csvStr = preview.csv.map { String(decoding: $0, as: UTF8.self) }
    emit(ReadingCheckResponse(
        readings: results,
        rows: preview.rows,
        unverified: preview.unverified,
        excluded: preview.excluded,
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
            let r = Reading(
                start: Date(timeIntervalSince1970: item.epoch ?? 0),
                bpm: item.bpm ?? 0,
                bundle: item.bundle ?? "com.apple.health.watch",
                product: item.product ?? "Watch7,1",
                manual: item.manual ?? false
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
    // Persistent pinned-TLS Desk sender: reads JSON-line commands from stdin, replies JSON lines on stdout.
    // Commands:
    //   {"cmd":"connect","port":...,"pin":"...","token":"..."}
    //   {"cmd":"send","epoch":...,"bpm":...}
    //   {"cmd":"ping"}
    //   {"cmd":"close"}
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
                    let r = Reading(
                        start: Date(timeIntervalSince1970: req["epoch"] as? Double ?? 0),
                        bpm: req["bpm"] as? Double ?? 0,
                        bundle: req["bundle"] as? String ?? "com.apple.health.watch",
                        product: req["product"] as? String ?? "Watch7,1",
                        manual: req["manual"] as? Bool ?? false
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
            relay.start(words[1], workout: workout)
            let limit = Date().addingTimeInterval(timeout)
            while relay.active,
                  relay.status == "Connecting securely…" || relay.status == "Requesting read access…",
                  Date() < limit {
                try? await Task.sleep(for: .milliseconds(10))
            }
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

public class HKSample: NSObject, @unchecked Sendable {
    public let startDate: Date
    public let sourceRevision: HKSourceRevision
    public let metadata: [String: Any]?
    public init(startDate: Date, sourceRevision: HKSourceRevision, metadata: [String: Any]?) {
        self.startDate = startDate
        self.sourceRevision = sourceRevision
        self.metadata = metadata
    }
}

public final class HKQuantitySample: HKSample, @unchecked Sendable {
    public let quantity: HKQuantity
    public init(startDate: Date, bpm: Double, bundle: String, product: String?, manual: Bool) {
        self.quantity = HKQuantity(bpm: bpm)
        let meta: [String: Any]? = manual ? [HKMetadataKeyWasUserEntered: true] : nil
        super.init(startDate: startDate, sourceRevision: HKSourceRevision(bundle: bundle, product: product), metadata: meta)
    }
}

public struct HKQueryOptions: OptionSet, Sendable {
    public let rawValue: Int
    public init(rawValue: Int) { self.rawValue = rawValue }
    public static let strictStartDate = HKQueryOptions(rawValue: 1 << 0)
}

public enum HKQuery {
    public static func predicateForSamples(withStart startDate: Date?, end endDate: Date?, options: HKQueryOptions = []) -> NSPredicate {
        NSPredicate(value: true)
    }
}

public struct HKSamplePredicate<SampleType: HKSample>: @unchecked Sendable {
    public static func quantitySample(type: HKQuantityType, predicate: NSPredicate? = nil) -> HKSamplePredicate<HKQuantitySample> {
        HKSamplePredicate<HKQuantitySample>()
    }
}

public struct HKSampleQueryDescriptor<Sample: HKSample>: @unchecked Sendable {
    public init(predicates: [HKSamplePredicate<Sample>], sortDescriptors: [SortDescriptor<Sample>]) {}
    public func result(for store: HKHealthStore) async throws -> [Sample] { [] }
}

public final class HKQueryAnchor: @unchecked Sendable {}

public final class FakeHealthController: @unchecked Sendable {
    public static let shared = FakeHealthController()
    private let lock = NSLock()
    private var nextQueryId = 0
    private var authRequests = 0
    private var queryStarts = 0
    private var continuations: [Int: AsyncThrowingStream<HKAnchoredObjectQueryDescriptor<HKQuantitySample>.Result, Error>.Continuation] = [:]
    private var stoppedIds: Set<Int> = []

    public func reset() {
        lock.lock()
        let old = Array(continuations.values)
        continuations.removeAll()
        stoppedIds.removeAll()
        authRequests = 0
        queryStarts = 0
        lock.unlock()
        for c in old { c.finish() }
    }

    public func recordAuth() {
        lock.lock()
        authRequests += 1
        lock.unlock()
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
            "last_query_id": nextQueryId,
            "stopped_ids": Array(stoppedIds).sorted(),
        ]
    }
}

public final class HKHealthStore: @unchecked Sendable {
    public init() {}
    public static func isHealthDataAvailable() -> Bool { true }
    public func requestAuthorization(toShare: Set<HKSampleType>, read: Set<HKObjectType>) async throws {
        FakeHealthController.shared.recordAuth()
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
import Foundation
import HealthKit

@MainActor
enum DeskRehearsal {
    static let relay = Relay()
    static var stopSink: AnyCancellable?

    static func state() -> [String: Any] {
        var out: [String: Any] = [
            "active": relay.active,
            "status": relay.status,
            "sent": relay.sent,
            "skipped": relay.skipped,
            "health": FakeHealthController.shared.snapshot(),
        ]
        if let latest = relay.latest {
            out["latest_utc"] = utcTimestamp(latest)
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
            // Wait briefly for anchored query registration
            let qLimit = Date().addingTimeInterval(1.5)
            while ((FakeHealthController.shared.snapshot()["query_starts"] as? Int ?? 0) == 0) && Date() < qLimit {
                try? await Task.sleep(for: .milliseconds(10))
            }
        case "deliver":
            let qid = cmd["query_id"] as! Int
            let age = cmd["age"] as? Double ?? 0.01
            let bpm = cmd["bpm"] as! Double
            let date = Date().addingTimeInterval(-age)
            let sample = HKQuantitySample(
                startDate: date,
                bpm: bpm,
                bundle: "com.apple.health.synthetic",
                product: "Watch7,1",
                manual: false
            )
            let delivered = FakeHealthController.shared.deliver(qid, samples: [sample])
            try? await Task.sleep(for: .milliseconds(120))
            extra["delivered"] = delivered
            extra["epoch"] = date.timeIntervalSince1970
            extra["utc"] = utcTimestamp(date)
        case "tick":
            relay.tick()
            try? await Task.sleep(for: .milliseconds(30))
        case "stop":
            relay.stop()
            try? await Task.sleep(for: .milliseconds(50))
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


def _check_prerequisites(root, mac_ref, mac_override_dir=None, watch_ref=None):
    """Check local offline prerequisites (cryptography>=42, swiftc, git refs)."""
    missing = []
    info = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
    }

    # 1. cryptography>=42 (required by real 77ecb4a mac_app/watch_relay.py)
    try:
        import cryptography  # noqa: F401
        ver = getattr(cryptography, "__version__", "0")
        info["cryptography"] = ver
        parsed = _parse_version_tuple(ver)
        if not parsed or parsed < (42, 0):
            missing.append({
                "dependency": "cryptography>=42",
                "detail": f"Found cryptography {ver}, require >=42 for real Mac v2 watch_relay.py TLS identity generation.",
                "action": "Run with a Python environment containing cryptography>=42 (e.g., Mac v2 .private/package/bin/python or a local venv).",
            })
    except ImportError:
        info["cryptography"] = None
        missing.append({
            "dependency": "cryptography>=42",
            "detail": "Python package 'cryptography' is not installed in the active interpreter.",
            "action": "Run with a Python that has cryptography>=42 (for example Mac v2's .private/package/bin/python, or create a venv with 'python3 -m pip install cryptography>=42').",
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

    # 3. WatchReference sources (either local worktree or git ref)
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

    # 4. Mac v2 source ref (git show <mac_ref>:mac_app/...) or override dir
    if mac_override_dir is not None:
        override = pathlib.Path(mac_override_dir)
        info["mac_commit"] = f"override:{override.name}"
        for fname in MAC_APP_FILES:
            if not (override / fname).is_file():
                missing.append({
                    "dependency": f"mac_override/{fname}",
                    "detail": f"Missing {fname} in {override}",
                    "action": "Provide all required mac_app files in mac_override_dir.",
                })
    else:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", f"{mac_ref}^{{commit}}"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            missing.append({
                "dependency": f"git ref {mac_ref}",
                "detail": (proc.stderr or proc.stdout).strip() or f"Cannot resolve {mac_ref}",
                "action": f"Ensure commit {mac_ref} (origin/qxlsz/pulse-mac) is fetched in local git objects, or pass --mac-ref.",
            })
        else:
            commit = proc.stdout.strip()
            info["mac_commit"] = commit
            for fname in MAC_APP_FILES:
                chk = subprocess.run(
                    ["git", "-C", str(root), "cat-file", "-e", f"{commit}:mac_app/{fname}"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if chk.returncode != 0:
                    missing.append({
                        "dependency": f"{mac_ref}:mac_app/{fname}",
                        "detail": f"File mac_app/{fname} missing in commit {commit[:7]}",
                        "action": "Pass --mac-ref pointing to origin/qxlsz/pulse-mac (77ecb4a).",
                    })

    return missing, info


def _build_headless_qt_modules():
    """Minimal in-memory PySide6 stub so real 77ecb4a mac_app/app.py runs headlessly without GUI."""

    class _Signal:
        def __init__(self):
            self._slots = []

        def connect(self, fn):
            self._slots.append(fn)

        def emit(self, *args, **kwargs):
            for fn in list(self._slots):
                fn(*args, **kwargs)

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

        def setWindowTitle(self, title):
            self._title = title

        def setMinimumSize(self, _w, _h):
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

    class _PushButton(_Widget):
        def __init__(self, text="", parent=None):
            super().__init__(parent)
            self._text = text
            self.clicked = _Signal()

        def setText(self, text):
            self._text = text

        def text(self):
            return self._text

    class _ComboBox(_Widget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._items = []
            self._idx = 0

        def addItem(self, label, data=None):
            self._items.append((label, data))

        def clear(self):
            self._items.clear()
            self._idx = 0

        def count(self):
            return len(self._items)

        def currentData(self):
            if 0 <= self._idx < len(self._items):
                return self._items[self._idx][1]
            return None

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

        def start(self):
            pass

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
    qtwidgets.QFileDialog = _FileDialog
    qtwidgets.QLineEdit = _LineEdit
    qtwidgets.QMessageBox = _MessageBox
    qtwidgets.QPushButton = _PushButton
    qtwidgets.QWidget = _Widget

    pyside6.QtCore = qtcore
    pyside6.QtGui = qtgui
    pyside6.QtWidgets = qtwidgets

    return {
        "PySide6": pyside6,
        "PySide6.QtCore": qtcore,
        "PySide6.QtGui": qtgui,
        "PySide6.QtWidgets": qtwidgets,
    }


class _IsolatedMacV2:
    """Extracts and loads exact Mac v2 (77ecb4a) modules in an isolated temp package."""

    def __init__(self, root, mac_ref, work_dir, mac_override_dir=None):
        self.root = pathlib.Path(root)
        self.mac_ref = mac_ref
        self.work_dir = pathlib.Path(work_dir)
        self.mac_override_dir = pathlib.Path(mac_override_dir) if mac_override_dir else None
        self.pkg_name = f"_isolated_mac_v2_{abs(hash((str(self.work_dir), time.monotonic_ns())))}"
        self.pkg_dir = self.work_dir / self.pkg_name
        self.hashes = {}
        self._saved_modules = {}
        self.watch_relay = None
        self.session = None
        self.charts = None
        self.app = None
        self.used_qt_stub = False

    def __enter__(self):
        self.pkg_dir.mkdir(parents=True, exist_ok=True)
        for fname in MAC_APP_FILES:
            if self.mac_override_dir is not None:
                raw = (self.mac_override_dir / fname).read_bytes()
            else:
                raw = subprocess.check_output(
                    ["git", "-C", str(self.root), "show", f"{self.mac_ref}:mac_app/{fname}"],
                    timeout=15,
                )
            (self.pkg_dir / fname).write_bytes(raw)
            self.hashes[f"mac_app/{fname}"] = _sha256_bytes(raw)

        # Hard-blocked native camera bridge: never discover or open cameras in dryrun.
        (self.pkg_dir / "native.py").write_text(
            "def discover():\n"
            "    raise AssertionError('Camera discovery is forbidden during offline rehearsal')\n"
            "def bridge():\n"
            "    raise AssertionError('Native camera bridge is forbidden during offline rehearsal')\n"
        )

        # Always use headless Qt stub for isolated offline rehearsal (no GUI window or Cocoa init).
        qt_mods = _build_headless_qt_modules()
        self.used_qt_stub = True
        for name, mod in qt_mods.items():
            self._saved_modules[name] = sys.modules.get(name)
            sys.modules[name] = mod

        sys.path.insert(0, str(self.work_dir))
        try:
            self.watch_relay = self._load_sub("watch_relay")
            self.session = self._load_sub("session")
            self.charts = self._load_sub("charts")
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
    """In-memory stand-in for QProcess so real Dashboard.tick/accept/stop run without subprocesses."""

    def closeWriteChannel(self):
        pass

    def waitForFinished(self, _ms):
        return True

    def kill(self):
        pass

    def deleteLater(self):
        pass


def _make_dashboard(mac):
    """Create a real 77ecb4a Dashboard instance ready to accept synthetic windows and relay ticks."""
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
    """Mirror exact 77ecb4a charts.py comparison panel strings using isolated charts.local."""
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
    """Return (watch_src_dir, file_hashes) from either git ref or local root."""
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


def _compile_desk_harness(watch_src, work_dir):
    """Compile WatchReference Swift sources against a temporary synthetic HealthKit module."""
    watch_src = pathlib.Path(watch_src)
    work_dir = pathlib.Path(work_dir)
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True, timeout=15).strip()
    support = sdk + "/System/iOSSupport"
    sdk_flags = [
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


class _DeskProcess:
    def __init__(self, binary):
        self.proc = subprocess.Popen(
            [str(binary)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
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
    # Uses a temporary loopback-enabled copy of Pairing.swift (never modifies repo file).
    pairing_src = (root / "Pairing.swift").read_text()
    if "octets[0] == 10 ||" in pairing_src:
        loopback_pairing = pairing_src.replace(
            "octets[0] == 10 ||",
            'host == "127.0.0.1" || octets[0] == 10 ||',
            1,
        )
    else:
        # Allow compilation even if a mutation test altered Pairing.swift's private-IP line.
        loopback_pairing = pairing_src
    relay_dir = work_dir / "relay"
    relay_dir.mkdir(exist_ok=True)
    pairing_tmp = relay_dir / "PairingLoopback.swift"
    pairing_tmp.write_text(loopback_pairing)
    relay_main = relay_dir / "main.swift"
    relay_main.write_text(RELAY_SWIFT_MAIN)
    relay_bin = work_dir / "relay_swift"
    sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True, timeout=15).strip()
    support = sdk + "/System/iOSSupport"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "-suppress-warnings",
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
    """Persistent pinned-TLS Desk sender using unmodified Swift Pairing.connection + Reading.frame."""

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


def _wait_poll_samples(receiver, min_count=1, timeout=2.0):
    deadline = time.monotonic() + timeout
    rows = []
    while time.monotonic() < deadline:
        fresh = receiver.poll()
        if fresh:
            rows.extend(fresh)
            if len(rows) >= min_count:
                return rows
        time.sleep(0.01)
    return rows


def _parse_watchref(link):
    url = urllib.parse.urlsplit(link)
    _, pin, token = url.path.split("/")
    return url.hostname, url.port, pin, token


def _diag(check_id):
    mapping = {
        "mac_v2_receiver_parity": "lan_interface_limit",
        "pairing_uri_validation": "invalid_pairing_uri",
        "wrong_tls_pin": "wrong_tls_pin",
        "wrong_bearer_token": "wrong_bearer_token",
        "plaintext_and_reused_link": "reused_or_closed_port",
        "malformed_frame_and_invalid_bpm": "invalid_pairing_uri",
        "future_clock_skew": "clock_skew_future",
        "first_provisional_comparison_workout": "no_provisional_match",
        "timing_and_abstention_boundaries": "no_provisional_match",
        "stale_freshness_and_historical_match": "stale_watch_display",
        "csv_fallback_and_private_export": "stale_watch_display",
        "clean_teardown_and_history_retention": "reused_or_closed_port",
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


def run_rehearsal(root=None, mac_ref=DEFAULT_MAC_REF, mac_override_dir=None, watch_ref=None, only=""):
    """Run the full isolated offline rehearsal and return a structured result dictionary."""
    root = pathlib.Path(root) if root else pathlib.Path(__file__).resolve().parent
    missing, host_info = _check_prerequisites(
        root, mac_ref, mac_override_dir=mac_override_dir, watch_ref=watch_ref
    )
    if missing:
        return {
            "ok": False,
            "exit_code": 2,
            "watch_ref": watch_ref,
            "watch_commit": host_info.get("watch_commit"),
            "mac_ref": mac_ref,
            "mac_commit": host_info.get("mac_commit"),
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

    with tempfile.TemporaryDirectory(prefix="watch_dryrun_") as tmp:
        work = pathlib.Path(tmp)
        watch_src, watch_hashes = _prepare_watch_sources(root, work, watch_ref=watch_ref)
        try:
            contract_bin, relay_bin = _compile_swift_harnesses(watch_src, work)
            desk_bin = _compile_desk_harness(watch_src, work) if want("desk_cancellation_stop_and_timeout") else None
        except subprocess.CalledProcessError as exc:
            return {
                "ok": False,
                "exit_code": 1,
                "watch_ref": watch_ref,
                "watch_commit": host_info.get("watch_commit"),
                "mac_ref": mac_ref,
                "mac_commit": host_info.get("mac_commit"),
                "root": str(root),
                "host": host_info,
                "provenance": {
                    "watch_source": f"git:{watch_ref}" if watch_ref else "worktree",
                    "watch_ref": watch_ref,
                    "watch_commit": host_info.get("watch_commit"),
                    "watch_files_sha256": watch_hashes,
                    "mac_source": f"override:{mac_override_dir}" if mac_override_dir else f"git:{mac_ref}",
                    "mac_ref": mac_ref,
                    "mac_commit": host_info.get("mac_commit"),
                },
                "prerequisites_missing": [],
                "checks": [{
                    "id": "swift_compile",
                    "category": "parity",
                    "ok": False,
                    "observed": {"stderr": (exc.stderr or exc.stdout or "").strip()},
                    "failures": ["Failed to compile WatchReference Swift sources in isolated temp dir"],
                    "diagnostic": "Check WatchReference Swift syntax and macOS CLT SDK installation.",
                }],
                "diagnostics_guide": DIAGNOSTICS_GUIDE,
            }

        with _IsolatedMacV2(root, mac_ref, work, mac_override_dir=mac_override_dir) as mac:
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
                "mac_source": f"override:{mac_override_dir}" if mac_override_dir else f"git:{mac_ref}",
                "mac_ref": mac_ref,
                "mac_commit": host_info.get("mac_commit"),
                "mac_files_sha256": dict(mac.hashes),
            }

            # 1. Mac v2 receiver parity & host address restrictions
            if want("mac_v2_receiver_parity"):
                local_bytes = (watch_src / "watch_relay.py").read_bytes()
                local_hash = _sha256_bytes(local_bytes)
                mac_hash = mac.hashes["mac_app/watch_relay.py"]
                failures = []
                if local_hash != mac_hash:
                    failures.append(
                        f"watch_relay.py drift: watch_reference ({local_hash[:12]}) != "
                        f"{mac_ref}:mac_app/watch_relay.py ({mac_hash[:12]})"
                    )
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
                # Verify loopback starts cleanly and emits exact URI contract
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
                _record(
                    checks,
                    "mac_v2_receiver_parity",
                    "parity",
                    not failures,
                    {
                        "watch_relay_identical": local_hash == mac_hash,
                        "sha256_prefix": mac_hash[:12],
                        "non_private_hosts_rejected": rejected_hosts,
                        "loopback_uri_valid": uri_ok,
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
                phone = _RelayProcess(relay_bin)
                try:
                    bad_reply = phone.cmd("pair", f"watchref://8.8.8.8:53218/{pin}/{tok}", "workout", "1.0")
                finally:
                    phone.close()
                expected_msg = "Paste a fresh pairing link from a Mac on a private IPv4 network."
                if bad_reply.get("active") is not False or bad_reply.get("status") != expected_msg:
                    failures.append(f"Relay.start invalid URI response unexpected: {bad_reply}")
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

            # 3. Wrong TLS certificate pin (stale link or MITM) -> token never sent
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
                    if res.get("status") != "Connection failed. Pair again.":
                        failures.append(f"Unexpected Relay wrong-pin status: {res.get('status')!r}")
                    if receiver.status != "waiting":
                        failures.append(f"Receiver did not stay waiting after wrong pin: {receiver.status!r}")
                    if receiver.poll():
                        failures.append("Receiver queued samples on wrong pin")
                    # Confirm genuine client can still pair after rejected pin probe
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
                        "receiver_remained_waiting": True if not failures else receiver.status,
                        "subsequent_valid_pair_ok": bool(valid_probe.get("authOk")) if not failures else False,
                    },
                    failures,
                )

            # 4. Wrong bearer token (matching pin, corrupted token)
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
                    if res.get("status") != "Disconnected. Pair again.":
                        failures.append(f"Unexpected Relay wrong-token status: {res.get('status')!r}")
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
                        "receiver_status_after_reject": status_before_close,
                    },
                    failures,
                )

            # 5. Plaintext probe, single-use link reuse rejection, and closed-port Relay behavior
            if want("plaintext_and_reused_link"):
                receiver = Receiver("127.0.0.1")
                failures = []
                try:
                    link = receiver.start()
                    _, port, pin, token = _parse_watchref(link)
                    # Plaintext probe must not authenticate or crash receiver
                    with socket.create_connection(("127.0.0.1", port), timeout=2) as plain:
                        plain.sendall((token + "\n").encode())
                    time.sleep(0.05)
                    if receiver.status != "waiting":
                        failures.append(f"Plaintext probe disturbed waiting receiver: {receiver.status!r}")
                    # First valid client consumes the single-use listener
                    first = _RelayProcess(relay_bin)
                    try:
                        r1 = first.cmd("pair", link, "workout", "3.0")
                        if not r1.get("active") or not str(r1.get("status", "")).startswith("Mac connected"):
                            failures.append(f"First valid pair failed: {r1}")
                        if not _wait_receiver_status(receiver, "connected"):
                            failures.append(f"Receiver not connected after first pair: {receiver.status!r}")
                        # Second client trying to reuse the exact same link must fail
                        second = _run_contract_swift(
                            contract_bin,
                            "--send-frames",
                            {"port": port, "pin": pin, "token": token, "frames": [], "sendPing": False},
                        )
                        if second["tlsReady"] or second["authOk"]:
                            failures.append(f"Reused single-use link unexpectedly connected: {second}")
                        # Also observe real Relay.swift on closed/reused port (NWConnection .waiting(ECONNREFUSED))
                        reused_phone = _RelayProcess(relay_bin)
                        try:
                            reused_res = reused_phone.cmd("pair", link, "workout", "0.4")
                            reused_phone.cmd("stop")
                        finally:
                            reused_phone.close()
                        if reused_res.get("status", "").startswith("Mac connected"):
                            failures.append(f"Relay connected on reused single-use link: {reused_res}")
                    finally:
                        first.close()
                finally:
                    receiver.close()
                _record(
                    checks,
                    "plaintext_and_reused_link",
                    "pairing_mistakes",
                    not failures,
                    {
                        "plaintext_rejected": True,
                        "second_client_error": second.get("errorState"),
                        "relay_on_closed_port_after_400ms": reused_res.get("status"),
                        "relay_active_on_closed_port": reused_res.get("active"),
                    },
                    failures,
                )

            # 6. Swift source/BPM filtering + Mac v2 malformed frame disconnect
            if want("malformed_frame_and_invalid_bpm"):
                failures = []
                base_epoch = 1767323040.0  # 2026-01-02T03:04:00.000Z
                req = {
                    "intervalStart": base_epoch,
                    "intervalDuration": 60.0,
                    "readings": [
                        {"label": "valid_watch", "epoch": base_epoch + 5.125, "bpm": 72.5, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                        {"label": "valid_max_bpm", "epoch": base_epoch + 10.0, "bpm": 300.0, "bundle": "com.apple.health.watch", "product": "Watch6,18", "manual": False},
                        {"label": "reject_manual", "epoch": base_epoch + 11.0, "bpm": 70.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": True},
                        {"label": "reject_iphone_product", "epoch": base_epoch + 12.0, "bpm": 70.0, "bundle": "com.apple.health.phone", "product": "iPhone16,2", "manual": False},
                        {"label": "reject_display_name", "epoch": base_epoch + 13.0, "bpm": 70.0, "bundle": "com.apple.health.watch", "product": "Apple Watch", "manual": False},
                        {"label": "reject_nil_product", "epoch": base_epoch + 14.0, "bpm": 70.0, "bundle": "com.apple.health.watch", "product": None, "manual": False},
                        {"label": "reject_third_party_bundle", "epoch": base_epoch + 15.0, "bpm": 70.0, "bundle": "org.example.watch", "product": "Watch7,1", "manual": False},
                        {"label": "reject_zero_bpm", "epoch": base_epoch + 16.0, "bpm": 0.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                        {"label": "reject_301_bpm", "epoch": base_epoch + 17.0, "bpm": 301.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                        {"label": "reject_nan_bpm", "epoch": base_epoch + 18.0, "bpmSpecial": "nan", "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                        {"label": "reject_inf_bpm", "epoch": base_epoch + 19.0, "bpmSpecial": "inf", "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                    ],
                }
                swift_out = _run_contract_swift(contract_bin, "--check-reading-and-csv", req)
                by_label = {r["label"]: r for r in swift_out["readings"]}
                for label in ("valid_watch", "valid_max_bpm"):
                    if not by_label[label].get("frame"):
                        failures.append(f"Expected valid Swift wire frame for {label}")
                for label in by_label:
                    if label.startswith("reject_") and by_label[label].get("frame") is not None:
                        failures.append(f"Invalid reading {label} unexpectedly emitted frame: {by_label[label].get('frame')}")

                # Verify real 77ecb4a Receiver drops connection on corrupt frames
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
                    "malformed_frame_and_invalid_bpm",
                    "pairing_mistakes",
                    not failures,
                    {
                        "swift_valid_encoded": 2,
                        "swift_invalid_filtered": sum(1 for k, v in by_label.items() if k.startswith("reject_") and v.get("frame") is None),
                        "receiver_corrupt_frames_dropped": f"{dropped}/{len(corrupt_payloads)}",
                    },
                    failures,
                )

            # 7. Future Watch timestamp (clock skew) -> skipped cleanly by Mac v2 Dashboard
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
                        failures.append(f"Expected 'Connected · Waiting for measurement', got: {status_line!r}")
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

            # 8. First successful provisional comparison (Watch workout -> Relay -> 77ecb4a Receiver -> Dashboard -> Session)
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

                    # Watch starts walk and emits first reading 72.5 BPM
                    phone.cmd("make", "w_begin", "walk1", "begin", "0")
                    r_begin = phone.cmd("send", "w_begin")
                    if r_begin.get("replies") != [1]:
                        failures.append(f"Workout begin rejected: {r_begin}")
                    time.sleep(0.02)
                    s1 = phone.cmd("make", "w_s1", "walk1", "sample", "0", "72.5")
                    r_s1 = phone.cmd("send", "w_s1")
                    if r_s1.get("replies") != [1]:
                        failures.append(f"First workout sample rejected: {r_s1}")
                    # Heartbeat tick on phone (PING -> PONG)
                    tick_res = phone.cmd("tick")
                    if not tick_res.get("active"):
                        failures.append(f"Phone dropped on heartbeat tick: {tick_res}")

                    # Wait for sample to land in real 77ecb4a Receiver queue
                    deadline = time.monotonic() + 2.0
                    while not rec._queue and time.monotonic() < deadline:
                        time.sleep(0.01)

                    # Feed synthetic accepted camera window (74.0 BPM) ending 0.4s after sample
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
                    if "Paired" not in ui.note or not ui.note.startswith("Relay"):
                        failures.append(f"Unexpected Mac pairing note: {ui.note!r}")
                    if delta_text != "+1.5" or not history_detail.startswith("History   ") or "·   Relay" not in history_detail:
                        failures.append(f"Unexpected charts history comparison: {history_detail!r}, {delta_text!r}")

                    # Duplicate timestamp is filtered by WorkoutGate; second distinct sample in same window hits 'Window already paired'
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

            # 9. Timing boundaries (MAX_LAG=1.6s, exact end half-open, camera abstention, frozen camera invalidation)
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

                    # Window 1: accepted at now - 6.0 (covers [now-26, now-6))
                    # Window 2: abstained (camera=None) at now - 3.0 (covers [now-23, now-3))
                    w1_end = round(now_utc - 6.0, 3)
                    w2_end = round(now_utc - 3.0, 3)
                    _feed_window(ui, w1_end, bpm=75.0, reading_id=1, status="accepted")
                    _feed_window(ui, w2_end, bpm=None, reading_id=2, status="abstained")

                    # Feed a synthetic frozen camera frame -> must NOT add a window and must clear live image/bpm
                    _feed_window(ui, now_utc - 1.0, bpm=80.0, reading_id=3, status="frozen")
                    if len(ui.session.windows) != 2:
                        failures.append(f"Frozen frame appended a window: len={len(ui.session.windows)}")
                    if ui.image is not None or ui.result.get("bpm") is not None:
                        failures.append(f"Frozen frame did not clear live preview/bpm: image={ui.image}, result={ui.result}")

                    # Send 4 real Swift-encoded Desk frames one-by-one over persistent pinned TLS
                    # so Dashboard.tick() itself polls each frame from 77ecb4a Receiver:
                    # a) Outside 1.6s tolerance: w1_end - 2.0 (lag=2.0 > 1.6)
                    # b) Exact w1_end boundary: stamp == w1_end -> bisect_right targets w2 (lag=3.0 > 1.6 -> Outside timing tolerance)
                    # c) Abstained window match: w2_end - 0.5 -> Camera abstained (counts in overlap, not pairs)
                    # d) No matching camera window yet: now_utc - 2.0 (> w2_end, age 2.0 >= 1.6 -> No matching camera window)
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
                        "windows_after_frozen": len(ui.session.windows),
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

                    # Historical camera window 45 s ago (camera 71.0 BPM)
                    hist_end = round(now_utc - 44.5, 3)
                    _feed_window(ui, hist_end, bpm=71.0, reading_id=1, status="accepted")

                    # 1) Delayed Desk reading (45 s old) sent via real Swift Reading.frame over live TLS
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
                    if "Historical pair" not in stale_match_note:
                        failures.append(f"Expected 'Historical pair' note for delayed match, got {stale_match_note!r}")
                    if ui.session.stats() != (1, 3.0, 3.0):
                        failures.append(f"Unexpected historical pair stats: {ui.session.stats()}")

                    # 2) Delayed Desk reading (30 s old) with no matching camera window
                    delayed_miss_ts = round(now_utc - 30.0, 3)
                    s2 = stream.req({"cmd": "send", "epoch": delayed_miss_ts, "bpm": 69.0})
                    p2 = stream.req({"cmd": "ping"})
                    if not (s2.get("ok") and p2.get("ok")):
                        failures.append(f"Delayed miss send failed: {s2}, {p2}")
                    ui.tick()
                    stale_miss_note = ui.note
                    if "Delayed sample skipped" not in stale_miss_note:
                        failures.append(f"Expected 'Delayed sample skipped' note, got {stale_miss_note!r}")

                    # 3) Live-to-stale aging transition: send fresh Swift reading (2 s old), then check watch_status at +0 s and +16 s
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

            # 11. Post-stop CSV fallback (real Swift Preview.csv -> real 77ecb4a Session.load + Session.export 0o600)
            if want("csv_fallback_and_private_export"):
                failures = []
                base = 1767323040.0  # 2026-01-02T03:04:00.000Z
                csv_req = {
                    "intervalStart": base,
                    "intervalDuration": 60.0,
                    "readings": [
                        # Two valid readings in same window: 5.125 (72.5) and 5.750 (73.0) -> Session.load prefers closest to end (73.0)
                        {"label": "r1", "epoch": base + 5.125, "bpm": 72.5, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                        {"label": "r2", "epoch": base + 5.750, "bpm": 73.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                        {"label": "r3", "epoch": base + 25.500, "bpm": 75.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": False},
                        {"label": "manual_skip", "epoch": base + 25.800, "bpm": 99.0, "bundle": "com.apple.health.watch", "product": "Watch7,1", "manual": True},
                    ],
                }
                swift_csv = _run_contract_swift(contract_bin, "--check-reading-and-csv", csv_req)
                csv_text = swift_csv.get("csv")
                if not csv_text or not csv_text.startswith("timestamp_utc,bpm\n"):
                    failures.append(f"Unexpected Swift Preview.csv output: {csv_text!r}")
                else:
                    csv_path = work / "watch-reference.csv"
                    csv_path.write_text(csv_text, encoding="utf-8", newline="")
                    sess = Session()
                    sess.append({"window_start": base - 14.0, "window_end": base + 6.0, "bpm": 74.0, "status": "accepted"}, 0.0)
                    sess.append({"window_start": base + 6.0, "window_end": base + 26.0, "bpm": 76.0, "status": "accepted"}, 0.0)
                    try:
                        matched, skipped = sess.load(str(csv_path))
                    except Exception as exc:
                        matched, skipped = 0, 0
                        failures.append(f"77ecb4a Session.load failed on real Swift CSV: {exc}")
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
                        if not lines or lines[0] != "window_start_utc,window_end_utc,timestamp_utc,camera_bpm,watch_bpm,camera_minus_watch_bpm,source":
                            failures.append(f"Unexpected export header: {lines[:1]}")
                        if len(lines) != 3:
                            failures.append(f"Expected 3 export lines (header + 2 pairs), got {len(lines)}")
                    except Exception as exc:
                        failures.append(f"Session.export failed: {exc}")
                _record(
                    checks,
                    "csv_fallback_and_private_export",
                    "csv_fallback",
                    not failures,
                    {
                        "swift_csv_rows": swift_csv.get("rows"),
                        "matched_skipped": [matched, skipped] if csv_text and csv_text.startswith("timestamp_utc,bpm\n") else None,
                        "export_mode": oct(mode) if not failures else None,
                    },
                    failures,
                )

            # 12. Clean teardown (Watch end -> Relay stops -> Receiver disconnects -> Mac retains history -> Reset clears)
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

                    # Watch ends workout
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

                    # Mac reset clears transient state
                    ui.reset()
                    if ui.watch_state != "Offline" or ui.watch_stamp is not None or ui.session.pairs or ui.session.windows:
                        failures.append(
                            f"Reset left residual state: watch_state={ui.watch_state!r}, "
                            f"watch_stamp={ui.watch_stamp}, pairs={len(ui.session.pairs)}, windows={len(ui.session.windows)}"
                        )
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
                        "history_retained_until_reset": True if not failures else False,
                    },
                    failures,
                )

            # 13. Desk-mode cancellation after rapid stop and past 20 s heartbeat timeout (before tick)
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

                    # (c) Desk provisional comparison + post-stop queued batch cancellation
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
    watch_label = (result.get("watch_commit") or result.get("watch_ref") or "worktree")[:12]
    if not result.get("watch_ref"):
        watch_label = f"worktree@{watch_label}"
    host = result.get("host", {})
    lines.append(
        f"Mac v2 ({mac_commit}) × WatchReference ({watch_label}) offline pairing rehearsal  "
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
        lines.append(
            f"  Provenance: watch={prov.get('watch_source')} ({str(prov.get('watch_commit') or '')[:12]}, Relay.swift={relay_sha})  ·  "
            f"mac={prov.get('mac_source')} ({str(prov.get('mac_commit') or '')[:12]}, watch_relay.py={mac_relay_sha})"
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
        description="One-command offline rehearsal of the exact Mac v2 (77ecb4a) and WatchReference pairing contract."
    )
    parser.add_argument(
        "--root",
        default=str(pathlib.Path(__file__).resolve().parent),
        help="Path to watch_reference directory (default: script directory)",
    )
    parser.add_argument(
        "--mac-ref",
        default=DEFAULT_MAC_REF,
        help=f"Git ref for Mac v2 mac_app sources (default: {DEFAULT_MAC_REF})",
    )
    parser.add_argument(
        "--watch-ref",
        default=None,
        help="Optional Git ref for WatchReference sources (e.g. 1b9a41d or 2475354); defaults to --root worktree",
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
