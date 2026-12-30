"""Attack tests for the Mac 0.4.2 stack (d8fefff). Plan: AUDIT_V042_PLAN.md. Results: AUDIT_V042_REPORT.md.

Everything is synthetic. No camera is opened, no private file is read, nothing uses the network.
Run one process at a time, from the repository root:

    QT_QPA_PLATFORM=offscreen python -m unittest mac_app.test_v042_audit

By default a test passes when the result is the one in the report, defects included. As a gate:

    MAC_V042_AUDIT_GATE=1   every row marked H in the plan must be safe (release blockers)
    MAC_V042_AUDIT_GATE=2   also every row marked C (named conditions)

Rows without a gate are only printed. The tests use few sessions, to stay quick. The full numbers
in the report come from the tables, which take the names of rows:

    python -m mac_app.test_v042_audit W1 W2 F1
"""
from __future__ import annotations

import ast
import contextlib
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "mac_app"
PLAN = APP / "AUDIT_V042_PLAN.md"
GATE = int(os.environ.get("MAC_V042_AUDIT_GATE") or 0)

# Gate letters from the plan. "-" has no gate.
GATES = dict(
    S1="H", S2="C", S3="H", S4="H", S5="-", S6="-", S7="H", S8="-",
    F1="H", F1R="-", F2="H", F3="H", F4="C", F5="C", F6="H", F7="-", F8="C", F9="C", F10="-",
    W0="H", W1="H", W2="C", W3="C", W4="C", W5="H", W6="C", W7="H", W8="C", W9="-", W10="H",
    W11="C", W13="C", W14="-",
    L1="H", L2="H", L3="H", L4="-", L5="C", L6="C", L7="-", L8="H", L9="-",
    P1="H", P3="C", P4="H", P5="H", P6="H", P7="C", P9="-", P10="H",
)
# F1R was added after the first results. It repeats F1 with the real face detector on a drawn face.
# Rows that are open at d8fefff. The default run demands exactly this picture.
OPEN = set("S1 S2 S5 S6 S8 F1 F1R F2 F3 F4 F5 F7 F9 W1 W8 W14 L1 L2 L4 L5 L6 L7 L9 P3 P7 P9".split())
SEEN = []


def finding(test, row, safe, seen):
    """Compare one row with the report, or as a gate demand that it is safe."""
    gate = GATES[row]
    SEEN.append(f"{row:4s} {gate} {'safe' if safe else 'OPEN'}  {seen}")
    if not GATE:
        test.assertEqual(bool(safe), row not in OPEN, f"{row} differs from the report: {seen}")
    elif gate == "H" or (gate == "C" and GATE > 1):
        test.assertTrue(safe, f"{row} ({gate}) is open: {seen}")


def tearDownModule():
    if SEEN:
        print("\n" + "\n".join(SEEN), file=sys.stderr)


# ---------------------------------------------------------------- Swift and the C interface

STANDINS = r"""
// Strict stand-ins for the camera classes, for test_v042_audit.py only. A type declared in the same
// module hides the imported one, so Camera.swift and CameraISPGuard.swift are compiled unchanged.
// Setters raise where the header of the macOS SDK says that the real ones raise.
import AVFoundation
import Foundation

func refuse(_ name: NSExceptionName, _ reason: String) { NSException(name: name, reason: reason, userInfo: nil).raise() }

enum Fake {
    static var before = AVAuthorizationStatus.authorized, after = AVAuthorizationStatus.authorized
    static var inputFails = false, startFails = false, name = "Synthetic"
    static var session: AVCaptureSession?
}

public final class AVFrameRateRange: NSObject {
    public let minFrameDuration: CMTime, maxFrameDuration: CMTime
    public var minFrameRate: Double { Double(maxFrameDuration.timescale) / Double(maxFrameDuration.value) }
    public var maxFrameRate: Double { Double(minFrameDuration.timescale) / Double(minFrameDuration.value) }
    init(_ shortest: CMTime, _ longest: CMTime) { minFrameDuration = shortest; maxFrameDuration = longest }
    func holds(_ time: CMTime) -> Bool {
        CMTimeCompare(time, minFrameDuration) >= 0 && CMTimeCompare(time, maxFrameDuration) <= 0
    }
}

public final class AVCaptureDevice: NSObject {
    public enum DeviceType { case builtInWideAngleCamera, external, continuityCamera }
    public enum Position { case unspecified }
    public enum CenterStageControlMode: Int { case user = 0, app = 1, cooperative = 2 }
    public enum SystemUserInterface { case videoEffects }
    public enum WhiteBalanceMode { case locked, autoWhiteBalance, continuousAutoWhiteBalance }
    public enum ExposureMode { case locked, autoExpose, continuousAutoExposure }
    public final class Format: NSObject {
        public var videoSupportedFrameRateRanges = [AVFrameRateRange(CMTime(value: 1, timescale: 30), CMTime(value: 1, timescale: 1))]
        public var isAutoVideoFrameRateSupported = false
    }
    public struct DiscoverySession {
        public init(deviceTypes: [DeviceType], mediaType: AVMediaType, position: Position) {}
        public var devices: [AVCaptureDevice] { all.filter(\.isConnected) }
    }

    public static let wasDisconnectedNotification = Notification.Name("fake.disconnected")
    public static let all = [AVCaptureDevice("cam-1"), AVCaptureDevice("cam-2")]
    public static var centerStageControlMode = CenterStageControlMode.user
    static var centerStage = false
    public static var isCenterStageEnabled: Bool {
        get { centerStage }
        set {
            if centerStageControlMode == .user { refuse(.invalidArgumentException, "centerStageEnabled in user mode") }
            centerStage = newValue
        }
    }
    public static var isStudioLightEnabled = false, isPortraitEffectEnabled = false
    public static var isBackgroundReplacementEnabled = false, reactionEffectsEnabled = false
    public static var reactionEffectGesturesEnabled = false
    public static func showSystemUserInterface(_ interface: SystemUserInterface) {}
    public static func authorizationStatus(for: AVMediaType) -> AVAuthorizationStatus { Fake.before }
    public static func requestAccess(for: AVMediaType, completionHandler: @escaping (Bool) -> Void) {
        Fake.before = Fake.after
        completionHandler(Fake.after == .authorized)
    }

    public let uniqueID: String
    public var localizedName: String { Fake.name }
    public var modelID = "UVC Camera VendorID_1133 ProductID_2093"
    public var deviceType = DeviceType.external
    public var isContinuityCamera = false, isConnected = true, isSuspended = false
    public var isCenterStageActive: Bool { AVCaptureDevice.centerStage }
    public var isStudioLightActive = false, isPortraitEffectActive = false, isBackgroundReplacementActive = false
    public var reactionEffectsInProgress: [Int] = []
    public var activeFormat = Format()
    public var whiteBalanceMode = WhiteBalanceMode.continuousAutoWhiteBalance, isAdjustingWhiteBalance = false
    public var exposureMode = ExposureMode.continuousAutoExposure, isAdjustingExposure = false
    public var minSupportedLockedVideoFrameDuration = CMTime.invalid
    var held = false, lockFails = false, automatic = false
    var shortest = CMTime.invalid, longest = CMTime.invalid
    init(_ id: String) { uniqueID = id }

    public func isWhiteBalanceModeSupported(_ mode: WhiteBalanceMode) -> Bool { false }
    public func isExposureModeSupported(_ mode: ExposureMode) -> Bool { false }
    public func lockForConfiguration() throws {
        if lockFails { throw NSError(domain: "Fake", code: 1, userInfo: [NSLocalizedDescriptionKey: "in use"]) }
        held = true
    }
    public func unlockForConfiguration() { held = false }
    public var isAutoVideoFrameRateEnabled: Bool {
        get { automatic }
        set {
            if !activeFormat.isAutoVideoFrameRateSupported { refuse(.invalidArgumentException, "autoVideoFrameRateEnabled is unsupported") }
            automatic = newValue
        }
    }
    func check(_ time: CMTime, _ name: String) {
        if !held { refuse(.genericException, "\(name) without lockForConfiguration") }
        if !time.isValid { return }
        if automatic { refuse(.invalidArgumentException, "\(name) while autoVideoFrameRateEnabled") }
        if !activeFormat.videoSupportedFrameRateRanges.contains(where: { $0.holds(time) }) {
            refuse(.invalidArgumentException, "\(name) \(time.value)/\(time.timescale) s is outside videoSupportedFrameRateRanges")
        }
    }
    public var activeVideoMinFrameDuration: CMTime {
        get { shortest }
        set { check(newValue, "activeVideoMinFrameDuration"); shortest = newValue }
    }
    public var activeVideoMaxFrameDuration: CMTime {
        get { longest }
        set { check(newValue, "activeVideoMaxFrameDuration"); longest = newValue }
    }
}

public final class AVCaptureDeviceInput: NSObject {
    public var isLockedVideoFrameDurationSupported = false
    var locked = CMTime.invalid
    public var activeLockedVideoFrameDuration: CMTime {
        get { locked }
        set {
            if !isLockedVideoFrameDurationSupported { refuse(.invalidArgumentException, "activeLockedVideoFrameDuration is unsupported") }
            locked = newValue
        }
    }
    public init(device: AVCaptureDevice) throws {
        if Fake.inputFails { throw NSError(domain: "Fake", code: 2) }
    }
}

final class AVCaptureSession: NSObject {
    enum Preset { case vga640x480, hd1280x720, medium }
    static let wasInterruptedNotification = Notification.Name("fake.interrupted")
    static let runtimeErrorNotification = Notification.Name("fake.error")
    var inputs: [AVCaptureDeviceInput] = [], outputs: [AVCaptureOutput] = []
    var isRunning = false, sessionPreset = Preset.medium
    override init() { super.init(); Fake.session = self }
    func beginConfiguration() {}
    func commitConfiguration() {}
    func canSetSessionPreset(_: Preset) -> Bool { true }
    func canAddInput(_: AVCaptureDeviceInput) -> Bool { true }
    func addInput(_ input: AVCaptureDeviceInput) { inputs.append(input) }
    func removeInput(_ input: AVCaptureDeviceInput) { inputs.removeAll { $0 === input } }
    func canAddOutput(_: AVCaptureOutput) -> Bool { true }
    func addOutput(_ output: AVCaptureOutput) { outputs.append(output) }
    func removeOutput(_ output: AVCaptureOutput) { outputs.removeAll { $0 === output } }
    func startRunning() { isRunning = !Fake.startFails }
    func stopRunning() { isRunning = false }
}

func status(_ raw: Any?) -> AVAuthorizationStatus {
    ["denied": .denied, "restricted": .restricted, "undecided": .notDetermined][raw as? String ?? ""] ?? .authorized
}

/// Set any of: before, after, input_fails, start_fails, name, center_stage, ranges (seconds as
/// [[numerator, denominator], [numerator, denominator]], shortest first), lock_fails, connected,
/// suspended, post (interrupted, error, unplugged), drop (forget the frame durations).
@_cdecl("fake_set")
public func fakeSet(_ text: UnsafePointer<CChar>) {
    let json = try! JSONSerialization.jsonObject(with: Data(String(cString: text).utf8)) as! [String: Any]
    let device = AVCaptureDevice.all[0], center = NotificationCenter.default
    if json["before"] != nil { Fake.before = status(json["before"]) }
    if json["after"] != nil { Fake.after = status(json["after"]) }
    if let on = json["input_fails"] as? Bool { Fake.inputFails = on }
    if let on = json["start_fails"] as? Bool { Fake.startFails = on }
    if let on = json["center_stage"] as? Bool { AVCaptureDevice.centerStage = on }
    if let on = json["lock_fails"] as? Bool { device.lockFails = on }
    if let on = json["connected"] as? Bool { device.isConnected = on }
    if let on = json["suspended"] as? Bool { device.isSuspended = on }
    if let text = json["name"] as? String { Fake.name = text }
    if let ranges = json["ranges"] as? [[[Int]]] {
        device.activeFormat.videoSupportedFrameRateRanges = ranges.map {
            AVFrameRateRange(CMTime(value: CMTimeValue($0[0][0]), timescale: CMTimeScale($0[0][1])),
                             CMTime(value: CMTimeValue($0[1][0]), timescale: CMTimeScale($0[1][1])))
        }
    }
    if json["drop"] != nil { device.shortest = .invalid; device.longest = .invalid }
    switch json["post"] as? String {
    case "interrupted": center.post(name: AVCaptureSession.wasInterruptedNotification, object: Fake.session)
    case "error": center.post(name: AVCaptureSession.runtimeErrorNotification, object: Fake.session)
    case "unplugged": device.isConnected = false; center.post(name: AVCaptureDevice.wasDisconnectedNotification, object: device)
    default: break
    }
}

@_cdecl("fake_state")
public func fakeState(_ buffer: UnsafeMutablePointer<UInt8>, _ capacity: Int) -> Int {
    let device = AVCaptureDevice.all[0]
    let state: [String: Any] = [
        "mode": AVCaptureDevice.centerStageControlMode.rawValue, "center_stage": AVCaptureDevice.centerStage,
        "shortest": device.shortest.isValid, "longest": device.longest.isValid, "held": device.held,
        "running": Fake.session?.isRunning == true, "inputs": Fake.session?.inputs.count ?? 0,
        "fps": device.shortest.isValid ? 1 / device.shortest.seconds : 0]
    let data = try! JSONSerialization.data(withJSONObject: state)
    data.copyBytes(to: buffer, count: min(capacity, data.count))
    return data.count
}
"""

# Runs in a child process, since an exception from the setters ends the process as in the real app.
CHILD = r"""
import ctypes as c, json, resource, sys, threading
lib, out = c.CDLL(sys.argv[1]), []
lib.pulse_open.argtypes, lib.pulse_open.restype = [c.c_char_p], c.c_int32
lib.pulse_close.restype = None
lib.pulse_read.argtypes, lib.pulse_read.restype = [c.c_void_p, c.c_size_t, c.POINTER(c.c_double)], c.c_int32
for name in ("pulse_isp_status", "fake_state"):
    getattr(lib, name).argtypes, getattr(lib, name).restype = [c.c_void_p, c.c_size_t], c.c_size_t
lib.fake_set.argtypes = [c.c_char_p]
buf, pixels, info = c.create_string_buffer(1 << 20), c.create_string_buffer(1 << 16), (c.c_double * 3)()
def text(fn, room=65536):
    n = fn(buf, room)
    return json.loads(buf.raw[:n]) if n else None
for step in json.loads(sys.argv[2]):
    op, *args = step if isinstance(step, list) else [step]
    if op == "open": out.append(lib.pulse_open((args or ["cam-1"])[0].encode()))
    elif op == "close": lib.pulse_close()
    elif op == "read": out.append(lib.pulse_read(pixels, len(pixels), info))
    elif op == "set": lib.fake_set(json.dumps(args[0]).encode())
    elif op == "state": out.append(text(lib.fake_state))
    elif op == "status": out.append(text(lib.pulse_isp_status))
    elif op == "room":  # Give the document less, exactly and more room than it needs, with marks behind it.
        need, seen = lib.pulse_isp_status(buf, 65536), []
        for room in (0, 1, need - 1, need, need + 1):
            c.memset(buf, 0xA5, 65536 + 64)
            n = lib.pulse_isp_status(buf, room)
            seen.append([room - need, n - need, buf.raw[room:room + 64] == b"\xa5" * 64 and (n == 0 or bool(json.loads(buf.raw[:n])))])
        out.append(seen)
    elif op == "cycles":
        lib.pulse_open(b"cam-1"); lib.pulse_close()
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        for _ in range(args[0]): lib.pulse_open(b"cam-1"); lib.pulse_isp_status(buf, 65536); lib.pulse_close()
        out.append((resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 2**20)
    elif op == "hammer":
        end, asked, broken = threading.Event(), [0], [0]
        def ask():
            mine = c.create_string_buffer(65536)
            while not end.is_set():
                n = lib.pulse_isp_status(mine, 65536); asked[0] += 1
                if n:
                    try: json.loads(mine.raw[:n])
                    except ValueError: broken[0] += 1
        thread = threading.Thread(target=ask); thread.start()
        for _ in range(args[0]): lib.pulse_open(b"cam-1"); lib.pulse_close()
        end.set(); thread.join(); out.append([asked[0], broken[0]])
print(json.dumps(out))
"""


# Added later: the setter that macOS itself uses for USB cameras, run on an empty dummy object. Replaced are
# the answers "locked for configuration" and "connected", the format, and the last step towards the hardware.
# No device is looked up, opened or asked for. It names private classes, so it is skipped where they are gone.
APPLE = r"""
#import <AVFoundation/AVFoundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
typedef id (*Make)(id, SEL, double, double, CMTime, CMTime);
static NSMutableArray *list; static id shape;
static id ranges(id s, SEL c) { return list; }
static id format(id s, SEL c) { return shape; }
static void note(id s, SEL c, CMTime t) {}
static BOOL yes(id s, SEL c) { return YES; }
int main(int argc, char **argv) { @autoreleasepool {  // wish/scale, then shortest/scale longest/scale for each range
    Class kind = NSClassFromString(@"AVFrameRateRange_Tundra"), camera = NSClassFromString(@"AVCaptureDALDevice");
    SEL make = NSSelectorFromString(@"frameRateRangeWithMinRate:maxRate:maxDuration:minDuration:"), set = NSSelectorFromString(@"setActiveVideoMinFrameDuration:");
    if (!camera || ![kind respondsToSelector:make] || ![camera instancesRespondToSelector:set]) return 3;
    CMTime v[64]; int n = 0;
    for (int i = 1; i + 1 < argc && n < 64; i += 2) v[n++] = CMTimeMake(atoll(argv[i]), atoi(argv[i + 1]));
    list = [NSMutableArray new];
    for (int i = 1; i + 1 < n; i += 2)
        [list addObject:((Make)objc_msgSend)(kind, make, (double)v[i+1].timescale/v[i+1].value, (double)v[i].timescale/v[i].value, v[i+1], v[i])];
    Class f = objc_allocateClassPair([NSObject class], "AuditFormat", 0), d = objc_allocateClassPair(camera, "AuditDevice", 0);
    class_addMethod(f, @selector(videoSupportedFrameRateRanges), (IMP)ranges, "@16@0:8");
    objc_registerClassPair(f); shape = [f new];
    class_addMethod(d, @selector(activeFormat), (IMP)format, "@16@0:8");
    class_addMethod(d, NSSelectorFromString(@"_setActiveVideoMinFrameDurationInternal:"), (IMP)note, "v40@0:8{?=qiIq}16");
    class_addMethod(d, NSSelectorFromString(@"isLockedForConfiguration"), (IMP)yes, "B16@0:8");
    class_addMethod(d, NSSelectorFromString(@"isDeviceConnected"), (IMP)yes, "B16@0:8");
    objc_registerClassPair(d);
    id __unsafe_unretained dummy = (__bridge id)(__bridge_retained void *)class_createInstance(d, 0);
    @try { ((void (*)(id, SEL, CMTime))objc_msgSend)(dummy, set, v[0]); puts("accepted"); }
    @catch (NSException *e) { printf("%s\n", e.name.UTF8String); }
    fflush(stdout); _exit(0);
} }
"""


def units(*intervals):
    """Single frame rates as USB cameras list them, from their frame intervals in units of 100 ns."""
    return [[[i, 10_000_000], [i, 10_000_000]] for i in intervals]


CAMERAS = {
    "a) single rates of a Logitech C920": units(333333, 416666, 500000, 666666, 1000000, 1333333, 2000000),
    "b) only 29.970030": [[[1001, 30000], [1001, 30000]]],
    "c) only 60.000240": units(166666),
    "d) 5 to 30.000030": [[[333333, 10_000_000], [1, 5]]],
    "e) 1 to 30": [[[1, 30], [1, 1]]],
    "e) 15 to 30": [[[1, 30], [1, 15]]],
}


class Swift:
    """Build the bridge once per process, next to the strict stand-ins."""

    folder = None

    @classmethod
    def build(cls):
        if cls.folder is None:
            cls.folder = tempfile.TemporaryDirectory(prefix="v042_")
            root = Path(cls.folder.name)
            (root / "standins.swift").write_text(STANDINS)
            sources = [str(p) for p in sorted(APP.glob("Camera*.swift"))]
            subprocess.run(["swiftc", "-j", "1", "-num-threads", "1", "-Onone", "-emit-library", "-target",
                            "arm64-apple-macos15.0", "-o", str(root / "Camera.dylib"), *sources, str(root / "standins.swift")],
                           check=True, capture_output=True, text=True)
        return str(Path(cls.folder.name) / "Camera.dylib")

    @classmethod
    def play(cls, *steps):
        """Run steps in a child. Returns (exit code, answers, last words of a crash)."""
        done = subprocess.run([sys.executable, "-c", CHILD, cls.build(), json.dumps(steps)], capture_output=True, text=True, timeout=60)
        why = re.search(r"reason: '([^']*)'", done.stderr)
        return done.returncode, json.loads(done.stdout) if done.returncode == 0 else None, why.group(1) if why else ""


def probe_s1():
    return {name: Swift.play(["set", dict(ranges=ranges)], "open", "state", "close") for name, ranges in CAMERAS.items()}


def probe_s3():
    """What each trouble returns, and whether the camera settings are released afterwards."""
    cases = {
        "denied": ([["set", dict(before="denied")], "open"], [-2]),
        "restricted": ([["set", dict(before="restricted")], "open"], [-3]),
        "denied at the prompt": ([["set", dict(before="undecided", after="denied")], "open"], [-2]),
        "granted at the prompt": ([["set", dict(before="undecided")], "open"], [1]),
        "unknown camera": ([["open", "nobody\u00e9\n"]], [-1]),
        "input refused": ([["set", dict(input_fails=True)], "open"], [-1]),
        "session does not start": ([["set", dict(start_fails=True)], "open"], [-1]),
        "unplugged": (["open", ["set", dict(post="unplugged")], "read"], [1, -1]),
        "unplugged, lock lost": (["open", ["set", dict(post="unplugged", lock_fails=True)], "read"], [1, -1]),
        "interrupted": (["open", ["set", dict(post="interrupted")], "read"], [1, -3]),
        "runtime error": (["open", ["set", dict(post="error")], "read"], [1, -3]),
        "suspended": (["open", ["set", dict(suspended=True)], "read"], [1, -3]),
        "device lock refused": ([["set", dict(lock_fails=True)], "open"], [1]),
    }
    again = [["set", dict(before="ok", input_fails=False, start_fails=False, lock_fails=False, connected=True, suspended=False)]]
    seen = {}
    for name, (steps, codes) in cases.items():
        code, answers, why = Swift.play(*steps, "status", "close", "state", "status", *again, "open", "read", "close", "state")
        if code:
            seen[name] = f"crash: {why}"
            continue
        *got, _, state, closed, opened, _, last = answers
        lost = name == "unplugged, lock lost"  # Nothing can be written to a camera that refuses the lock.
        fine = (got == codes and state["mode"] == 0 and not state["held"] and not state["running"] and not state["inputs"]
                and (lost or not state["shortest"]) and closed is None and opened == 1 and last["mode"] == 0 and not last["shortest"])
        seen[name] = "ok" if fine else f"returned {got} for {codes}, then {state}, {opened}, {last}"
    return seen


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc")
class CameraGuard(unittest.TestCase):
    def test_s1_every_listed_frame_rate_can_be_opened(self):
        seen = probe_s1()
        crashed = {name: why for name, (code, _, why) in seen.items() if code}
        finding(self, "S1", not crashed, f"{len(crashed)} of {len(seen)} cameras end the worker: {crashed}")

    @unittest.skipUnless(shutil.which("clang"), "needs clang")
    def test_s1_the_stand_ins_agree_with_macos(self):
        """The real setter raises for the same cameras, and takes a duration that the camera lists."""
        with tempfile.TemporaryDirectory() as folder:
            source, tool = Path(folder)/"apple.m", Path(folder)/"apple"
            source.write_text(APPLE)
            subprocess.run(["clang", "-fobjc-arc", "-w", "-framework", "AVFoundation", "-framework", "CoreMedia", "-framework",
                            "Foundation", "-o", str(tool), str(source)], check=True, capture_output=True)

            def ask(wish, ranges):
                done = subprocess.run([str(tool), *map(str, wish), *(str(v) for pair in ranges for limit in pair for v in limit)],
                                      capture_output=True, text=True, timeout=30)
                if done.returncode:
                    self.skipTest(f"this macOS has other private classes, exit {done.returncode}")
                return done.stdout.strip()
            for name, ranges in CAMERAS.items():
                wish = {"b": (1000, 29970), "c": (1000, 60000)}.get(name[0], (1, 30))  # What the guard asks for.
                with self.subTest(camera=name):
                    self.assertEqual(ask(wish, ranges), "NSInvalidArgumentException" if name[0] in "abc" else "accepted")
                    self.assertEqual(ask(ranges[0][0], ranges), "accepted")

    def test_s2_center_stage_switch_is_restored(self):
        code, answers, _ = Swift.play(["set", dict(center_stage=True)], "open", "state", "close", "state", "open", "close", "state")
        self.assertEqual(code, 0)
        during, first, second = answers[1], answers[2], answers[4]
        self.assertEqual((during["mode"], during["center_stage"]), (1, False))
        self.assertEqual((first["mode"], second["mode"]), (0, 0))
        finding(self, "S2", first["center_stage"] and second["center_stage"],
                f"switch after the first close: {first['center_stage']}, after the second: {second['center_stage']}")

    def test_s3_trouble_never_crashes_and_releases_the_camera(self):
        bad = {k: v for k, v in probe_s3().items() if v != "ok"}
        finding(self, "S3", not bad, f"not as documented: {bad}")

    def test_s4_status_interface_keeps_its_limits(self):
        names = ["a \"quote\" and \\ and \n", "\U0001F4F7 \u202e", "x" * 70_000]
        for i, name in enumerate(names):
            code, answers, _ = Swift.play(["set", dict(name=name)], "open", "status", "close", "status")
            self.assertEqual(code, 0)
            with self.subTest(name=name[:12]):
                self.assertIsNone(answers[2])
                self.assertEqual(answers[1] and answers[1]["device_name"], None if i == 2 else name)
        code, (_, rooms), _ = Swift.play("open", "room")
        whole = [[short < 0, n == 0 if short >= 0 else True, marks] for short, n, marks in rooms]
        code2, (growth,), _ = Swift.play(["cycles", 1000])
        code3, ((asked, broken),), _ = Swift.play(["hammer", 200])
        safe = not (code or code2 or code3 or broken) and all(b and m for _, b, m in whole) and growth < 8
        finding(self, "S4", safe, f"rooms {rooms}, growth {growth:.1f} MB in 1,000 cycles, {broken} broken of {asked} answers during 200 cycles")

    def test_s5_status_follows_the_camera(self):
        _, answers, _ = Swift.play("open", ["set", dict(drop=1)], "state", "status")
        self.assertFalse(answers[1]["shortest"])
        finding(self, "S5", not answers[2]["cfr"]["is_locked"], f"after macOS drops the lock the status says {answers[2]['cfr']}")

    def test_s7_type_check(self):
        done = subprocess.run(["swiftc", "-j", "1", "-num-threads", "1", "-typecheck", "-warnings-as-errors", "-target",
                               "arm64-apple-macos15.0", *map(str, sorted(APP.glob("Camera*.swift")))], capture_output=True, text=True)
        finding(self, "S7", done.returncode == 0, f"exit {done.returncode} {done.stderr[:300]}")


# ---------------------------------------------------------------- Pictures, people and streams

import numpy as np  # noqa: E402  (the rows above need neither this nor OpenCV)

with contextlib.suppress(ImportError):
    import cv2
    cv2.setNumThreads(1)

FPS, WIDE, HIGH = 30, 640, 480
SKIN, PULSE = np.array([165., 122., 95.]), np.array([.0007, .0045, .0008])
USER = (240., 150., 160., 190.)  # x, y, width, height in a 640 x 480 picture.
BEHIND = (470., 170., 90., 107.)


def wander(rate, seconds, rng, swing=1.5):
    """A heart rate for every frame, around `rate` or along the function `rate`."""
    t = np.arange(int(round(seconds*FPS)))/FPS
    base = rate(t) if callable(rate) else np.full(len(t), float(rate))
    return base + swing*np.sin(2*np.pi*t/rng.uniform(12, 25) + rng.uniform(0, 2*np.pi))


def person(rng, seconds, rate=None, *, skin=SKIN):
    """Colours of forehead and cheeks, (frames, 3 regions, RGB). Without a rate it is a still photo.

    `rate` is a number, or the rate of every frame from wander().
    """
    n = int(round(seconds*FPS))
    x = skin*rng.uniform(.90, 1.08, 3)[:, None]*np.ones((n, 1, 1))
    if rate is not None:
        rates = rate if isinstance(rate, np.ndarray) else wander(rate, seconds, rng)
        phase = 2*np.pi*np.cumsum(rates)/60/FPS + rng.uniform(0, 2*np.pi)
        beat = np.sin(phase) + .2*np.sin(2*phase + rng.uniform(0, 2*np.pi))
        gain = rng.uniform(.6, 1.3)*rng.uniform(.85, 1.15, 3)
        x = x*(1 + beat[:, None, None]*gain[None, :, None]*PULSE)
    return x


def grain(rng, n, independent=.25, shared=.10):
    """Sensor noise of the region averages, plus slow noise that all regions share."""
    slow, kick = np.empty(n), rng.normal(0, shared*math.sqrt(1 - .98**2), n)
    slow[0] = rng.normal(0, shared)
    for i in range(1, n):
        slow[i] = .98*slow[i-1] + kick[i]
    return rng.normal(0, independent, (n, 3, 3)) + slow[:, None, None]


class Frame(np.ndarray):
    """A picture that also carries the region colours, so that most rows need not paint faces."""

    colours, cut = None, False


def colour_decoder(base, name="POSDecoder", **kwargs):
    """The shipped decoder with its sampling step replaced. Everything after it is unchanged."""
    def sample(self, frame, t):
        # Without the lock the script itself is the detector, and a missed face ends the window as shipped.
        empty = isinstance(self.detector, Boxes) and not len(self.detector.detectMultiScale(frame))
        return (None if frame.cut or empty else frame.colours), ({"cut"} if frame.cut else set()), [(0, 0, 1, 1)]*3
    return type(name, (base,), {"_sample": sample})(**kwargs)


class Boxes:
    """A face detector that follows a script. `at(t, call)` returns boxes in picture coordinates."""

    def __init__(self, at):
        self.at, self.t, self.calls = at, 0., 0

    def detectMultiScale(self, small, *args, **kwargs):
        boxes, scale = self.at(self.t, self.calls), small.shape[1]/WIDE
        self.calls += 1
        return np.array(boxes, float)*scale if len(boxes) else ()


class Idle:
    """Stands for the pulse decoder where only the lock matters."""

    batch = box = None

    def __init__(self, detector):
        self.detector = detector

    def reset(self):
        pass

    def push(self, frame, t):
        return dict(reading_id=0, status="collecting", bpm=None, window_start=None, window_end=None)


def follow(at, seconds):
    """Drive the lock alone. Returns the status of every frame."""
    from mac_app.capture import FaceLockGuard
    eyes = Boxes(at)
    guard, picture = FaceLockGuard(Idle(eyes)), np.zeros((HIGH, WIDE, 3), np.uint8)
    seen = []
    for i in range(int(seconds*FPS)):
        eyes.t = i/FPS
        seen.append(guard.push(picture, 100 + eyes.t)["status"])
    return seen


def paint(picture, box, rgb, rng):
    """One face whose region averages are exactly `rgb`, by dithering the fraction."""
    from macpulse.stream import REGIONS
    x, y, w, h = box
    picture[int(y):int(y+h), int(x):int(x+w)] = np.round(rgb.mean(0)[::-1])
    for (left, top, right, bottom), colour in zip(REGIONS, rgb[:, ::-1]):
        patch = picture[int(y+top*h)-3:int(y+bottom*h)+3, int(x+left*w)-3:int(x+right*w)+3]
        patch[:] = np.floor(colour)
        patch += (rng.random(patch.shape) < colour % 1).astype(np.uint8)


def capture_run(frames, eyes, *, lock=True, short=True, decoder=None):
    """The app's own worker loop over (time, picture). Returns every message it sends."""
    from mac_app import capture
    from macpulse.pos_decoder import POSDecoder
    stop, sent = threading.Event(), []

    class Camera:
        code, stamp = 1, None

        def read(self):
            item = next(frames, None)
            if item is None:
                stop.set()
                return False, None
            self.stamp, picture = item
            eyes.t = self.stamp - 100
            return True, picture

        def release(self):
            pass

    def factory(_):
        made = decoder() if decoder else POSDecoder()
        made.detector = eyes
        return made

    with patch.object(capture, "send", lambda meta, pixels=b"": sent.append(meta)):
        capture.run(None, stop, Camera, factory, face_lock=lock, short_window_pos=short)
    return sent


def numbers(sent):
    """Every accepted number once: (end of its window, BPM, the result)."""
    seen, last = [], -1
    for meta in sent:
        r = meta.get("result") or {}
        if r.get("status") == "accepted" and r.get("bpm") is not None and r["reading_id"] > last:
            last = r["reading_id"]
            seen.append((r["window_end"] - 100, r["bpm"], r))
    return seen


# ---------------------------------------------------------------- Face lock

def lean(rng, width):
    """One person sits still, leans sideways once and stays there. Nobody else is in the picture."""
    start, length, way = 3 + rng.uniform(0, 8/FPS), rng.uniform(.4, 1.), rng.choice([-1, 1])

    def at(t, call):
        s = min(1., max(0., (t - start)/length))
        shift = way*width*USER[2]*(10*s**3 - 15*s**4 + 6*s**5)
        return [np.add(USER, [shift, 0, 0, 0]) + rng.normal(0, .015*USER[2], 4)]
    return at


def probe_f1(each=60):
    """Share of leans that the lock reports as several people."""
    table = {}
    for width in (.3, .5, .8):
        seen = [set(follow(lean(np.random.default_rng([41000, int(width*10), i]), width), 6)) for i in range(each)]
        table[width] = sum("multiple_faces" in s for s in seen)/each
    return table


def drawn_face():
    """A drawing, not a photo, that OpenCV's cascade takes for a face. Its box is about 176 px wide."""
    picture, middle = np.full((560, 480, 3), (70, 66, 60), np.uint8), (240, 250)

    def disc(x, y, wide, high, colour):
        cv2.ellipse(picture, (middle[0] + int(2*x), middle[1] + int(2*y)), (int(2*wide), max(1, int(2*high))), 0, 0, 360, colour, -1, cv2.LINE_AA)
    disc(0, -14, 76, 104, (28, 30, 36))
    disc(0, 70, 30, 60, (105, 132, 175))
    disc(0, 8, 63, 87, (124, 154, 200))
    for side in (-1, 1):
        for x, y, wide, high, colour in ((27, -14, 19, 11, (88, 110, 150)), (27, -31, 20, 5, (40, 46, 60)), (27, -12, 13, 6.5, (205, 210, 215)),
                                         (27, -12, 6.5, 6.5, (35, 40, 50)), (36, 26, 17, 13, (116, 142, 200)), (7, 30, 4, 2.6, (66, 82, 120))):
            disc(side*x, y, wide, high, colour)
    disc(0, 8, 7, 24, (140, 170, 214))
    disc(0, 53, 23, 6.5, (88, 86, 150))
    disc(0, 52, 21, 1.6, (50, 50, 96))
    return cv2.GaussianBlur(picture, (0, 0), 2.6)


def sitter(rng, side, size, tilt, lean_by=0.):
    """What the real detector sees of the drawn face, with slow natural movement and at most one lean."""
    face = drawn_face()
    eyes = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

    def drift(spread):
        pace, phase, part = rng.uniform(.04, .45, 4), rng.uniform(0, 6.28, 4), rng.uniform(.5, 1, 4)
        part *= spread/math.sqrt((part*part).sum()/2)
        return lambda t: float((part*np.sin(6.28*pace*t + phase)).sum())
    x, y, k, roll = drift(side*150), drift(side*110), drift(size), drift(tilt)
    start, length, way, turn = 3 + rng.uniform(0, 8/FPS), rng.uniform(.4, 1.), rng.choice([-1, 1]), rng.uniform(-8, 8)

    def at(t, call):
        s = min(1., max(0., (t - start)/length))
        s = (10*s**3 - 15*s**4 + 6*s**5) if lean_by else 0.
        place = cv2.getRotationMatrix2D((240, 250), roll(t) + turn*s, (1 + k(t))/2)
        place[:, 2] += 320 + x(t) + way*lean_by*176*s - 240, 235 + y(t) - 250
        view = cv2.warpAffine(face, place, (WIDE, HIGH), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT, borderValue=(70, 66, 60))
        view = np.clip(cv2.cvtColor(view, cv2.COLOR_BGR2GRAY) + rng.normal(0, 2, (HIGH, WIDE)), 0, 255).astype(np.uint8)
        small = cv2.resize(view, None, fx=.5625, fy=.5625, interpolation=cv2.INTER_AREA)
        return np.array(eyes.detectMultiScale(small, 1.15, 5, minSize=(30, 30)), float).reshape(-1, 4)/.5625
    return at


def probe_f1r(leans=24, sitters=4):
    """F1 with the real cascade: false stops while sitting for a minute, and share of leans that stop the app."""
    table = {}
    for name, how in (("calm", (.02, .015, 1.5)), ("lively", (.05, .03, 3.))):
        seen = [follow(sitter(np.random.default_rng([41500, i]), *how), 60) for i in range(sitters)]
        table[name] = f"{sum('multiple_faces' in s for s in seen)} of {sitters} minutes"
    for width in (.3, .5, .8):
        seen = [follow(sitter(np.random.default_rng([41600, int(width*10), i]), .01, .01, 1., width), 6) for i in range(leans)]
        table[width] = sum("multiple_faces" in s for s in seen)/leans
    return table


def probe_f2(seconds=10):
    """Two people from the first frame: what the lock says, and what the released app says."""
    from macpulse.pos_decoder import POSDecoder
    seen = {}
    for name, size in (("same size", 1.), ("half the area", math.sqrt(.5))):
        second = (450., 150., 160.*size, 190.*size)
        first = (60., 150., 160., 190.)
        new = follow(lambda t, call: [first, second], seconds)
        decoder = POSDecoder()
        decoder.detector = Boxes(lambda t, call: [first, second])
        today = decoder.push(np.zeros((HIGH, WIDE, 3), np.uint8), 100.)["status"]
        seen[name] = dict(new=sorted(set(new)), stops="multiple_faces" in new[:FPS], today=today)
    return seen


def probe_f3(seed=43000):
    """The locked user turns away. A smaller face behind stays. Whose pulse is shown next?"""
    rng = np.random.default_rng(seed)
    away, total = 15., 31.
    n = int(total*FPS)
    user = person(rng, total, 72) + grain(rng, n)
    other = person(rng, total, 114, skin=SKIN*[.98, 1., 1.02]) + grain(rng, n)

    def frames():
        base = np.full((HIGH, WIDE, 3), (52, 46, 42), np.uint8)
        for i in range(n):
            picture = base.copy()
            picture[0, 0] = i % 251, i//251, 17
            paint(picture, BEHIND, other[i], rng)
            if i/FPS < away:
                paint(picture, USER, user[i], rng)
            yield 100 + i/FPS, picture

    script = lambda t, call: [USER, BEHIND] if t < away else [BEHIND]
    sent = [m for m in capture_run(frames(), Boxes(script)) if "result" in m]
    stops = [i for i, m in enumerate(sent) if "multiple_faces" in m["result"]["status"]]
    sent = sent[:stops[0]] if stops else sent  # The app ends the capture at this message.
    after = [(round(end, 1), bpm) for end, bpm, r in numbers(sent) if r["window_start"] - 100 > away]
    # Added later: the user only looks away for 2 s, with the same face behind, and alone.
    glance = lambda *others: "multiple_faces" in follow(lambda t, call: [*others] if 5 <= t < 7 else [USER, *others], 9)
    return dict(before=sorted({bpm for end, bpm, _ in numbers(sent) if end < away}), after=after, stopped=bool(stops),
                looks_away_2_s=dict(with_a_face_behind="stops" if glance(BEHIND) else "goes on", alone="stops" if glance() else "goes on"))


def probe_f5(sessions=6):
    """A swap within one missed detection. Seconds during which A's rate is still shown."""
    from macpulse.decoder import PulseDecoder
    from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
    from macpulse.pos_decoder import POSDecoder
    from mac_app.capture import FaceLockGuard
    from mac_app.short_window_pos import ShortWindowPOSGuard
    table = {}
    with tempfile.TemporaryDirectory() as folder:
        model, _ = write_synthetic_model_pair(folder)
        for path in ("POS", "private model"):
            for name, redder in (("same skin", 1.), ("8% redder", 1.08)):
                late = []
                for s in range(sessions):
                    rng = np.random.default_rng([43500, s])
                    missed, total = 94, 45
                    swap = missed*8/FPS + .1
                    k, n = int(swap*FPS), total*FPS
                    x = np.concatenate([person(rng, total, 72)[:k], person(rng, total, 96, skin=SKIN*[redder, 1, 1])[k:]])
                    if redder == 1.:
                        x[k:] *= x[:k].mean(0)/x[k:].mean(0)  # The same skin in every region.
                    x += grain(rng, n)
                    decoder = (colour_decoder(POSDecoder) if path == "POS" else
                               colour_decoder(PulseDecoder, "PulseDecoder", model_path=model, weight_loader=load_synthetic_weights, device="cpu"))
                    decoder.detector = eyes = Boxes(lambda t, call: [] if call == missed else [USER])
                    guard = FaceLockGuard(ShortWindowPOSGuard(decoder) if path == "POS" else decoder)
                    picture, sent = np.zeros((HIGH, WIDE, 3), np.uint8).view(Frame), []
                    for i in range(n):
                        eyes.t, picture.colours = i/FPS, x[i]
                        sent.append(dict(result=guard.push(picture, 100 + i/FPS)))
                    late.append(sum(end > swap + 1 and abs(bpm - 72) <= 2.5 for end, bpm, _ in numbers(sent)))
                table[path, name] = late
    return table


def probe_f6(scripts=200, seconds=12, seed=44000):
    """Random trouble. Nothing from before a new epoch may survive it."""
    from macpulse.pos_decoder import POSDecoder
    from mac_app.capture import FaceLockGuard
    from mac_app.short_window_pos import ShortWindowPOSGuard
    broken, accepted, epochs = [], 0, 0
    for s in range(scripts):
        rng = np.random.default_rng([seed, s])
        x = person(rng, seconds, rng.uniform(60, 110)) + grain(rng, seconds*FPS)
        trouble = [(rng.uniform(0, seconds*rng.uniform(.2, 1)), rng.choice(["miss", "jump", "second", "size", "cut", "gap"]),
                    rng.uniform(.1, 1.2)) for _ in range(rng.integers(0, 5))]
        now = lambda kind, t: any(k == kind and a <= t < a + d for a, k, d in trouble)

        def at(t, call):
            box = np.add(USER, [90, 0, 0, 0]) if now("jump", t) else USER
            return [] if now("miss", t) else [box, (20., 160., 150., 180.)] if now("second", t) else [box]
        decoder = colour_decoder(POSDecoder)
        decoder.detector = eyes = Boxes(at)
        guard = FaceLockGuard(ShortWindowPOSGuard(decoder))
        big, small = (np.zeros((h, w, 3), np.uint8).view(Frame) for h, w in ((HIGH, WIDE), (360, WIDE)))
        clock, born, epoch, reading = 100., 100., 0, 0
        for i in range(len(x)):
            clock += 1/FPS + rng.uniform(-.008, .008) + (.7 if now("gap", i/FPS) and not now("gap", (i-1)/FPS) else 0)
            picture = small if now("size", i/FPS) else big
            eyes.t, picture.colours, picture.cut = i/FPS, x[i], bool(now("cut", i/FPS) and rng.random() < .1)
            r = guard.push(picture, clock)
            if guard.lock.identity_epoch != epoch:
                if guard.lock.identity_epoch < epoch:
                    broken.append((s, i, "epoch went back"))
                epoch, born, epochs = guard.lock.identity_epoch, clock, epochs + 1
            if decoder.batch and decoder.batch[0][0] < born - 1e-9:
                broken.append((s, i, "older sample left"))
            if r["reading_id"] < reading:
                broken.append((s, i, "reading ID went back"))
            reading = r["reading_id"]
            if r["status"] == "accepted" and r["bpm"] is not None:
                accepted += 1
                if r["window_start"] < born - .11:
                    broken.append((s, i, "window starts before the epoch"))
    return dict(broken=broken, accepted_frames=accepted, epochs=epochs)


def probe_f8():
    """Broken boxes. Returns (exceptions, locks on a broken box)."""
    from mac_app.face_lock import LockState, PrimaryFaceLock, detections_from_boxes
    nan, inf = math.nan, math.inf
    kinds = [(nan, 1, 160, 190), (240, inf, 160, 190), (240, 150, nan, 190), (240, 150, 160, -190), (240, 150, 0, 190),
             (1e308, 1e308, 1e308, 1e308), (-9e5, -9e5, 160, 190), (9e5, 150, 160, 190), (240, 150, 1e7, 1e7), (-400, -400, 5000, 5000)]
    errors, locks = [], []
    for kind in kinds + ["many"]:
        lock = PrimaryFaceLock()
        try:
            for i in range(90):
                boxes = [(j % 25*25, j//25*24, 40, 40) for j in range(500)] if kind == "many" else [kind]
                lock.step(i/FPS, detections_from_boxes(boxes, scale=.5625), is_detector_tick=i % 8 == 0)
                if lock.state == LockState.LOCKED:
                    locks.append(kind)
                    break
        except Exception as error:
            errors.append((kind, repr(error)))
    return errors, locks


def probe_f9(seconds=10):
    """One steady face near the top edge: the new status, and what the released app does with it."""
    from macpulse.pos_decoder import POSDecoder
    box = (240., .02*HIGH, 160., 190.)
    rng = np.random.default_rng(45000)
    x = person(rng, 3, 75) + grain(rng, 3*FPS)
    decoder, today = POSDecoder(), set()
    decoder.detector = Boxes(lambda t, call: [box])
    for i in range(3*FPS):
        picture = np.full((HIGH, WIDE, 3), 50, np.uint8)
        paint(picture, box, x[i], rng)
        today.add(decoder.push(picture, 100 + i/FPS)["status"])
    return sorted(set(follow(lambda t, call: [box], seconds))), sorted(today)


def probe_f10(each=10, seconds=60):
    """A person who sits still under a jittery detector: false stops and lost locks per minute."""
    table = {}
    for jitter in (.02, .04, .06, .08):
        stops = losses = 0
        for i in range(each):
            rng = np.random.default_rng([45500, int(jitter*100), i])
            seen = follow(lambda t, call: [np.array(USER) + rng.normal(0, jitter*USER[2], 4)], seconds)
            stops += "multiple_faces" in seen
            losses += any(s == "face" for s in seen[FPS:])
        table[jitter] = (stops, losses, each)
    return table


class FaceLock(unittest.TestCase):
    def test_f1_leaning_alone_is_not_several_people(self):
        table = probe_f1(20)
        finding(self, "F1", not any(table.values()), f"share of leans reported as several faces: {table}")

    def test_f1r_leaning_alone_under_the_real_detector(self):
        table = probe_f1r(8, 1)
        self.assertEqual((table["calm"], table["lively"]), ("0 of 1 minutes",)*2)
        finding(self, "F1R", not any(v for v in table.values() if isinstance(v, float)), f"{table}")

    def test_f2_two_people_at_the_start_stop_the_app(self):
        seen = probe_f2(3)
        self.assertTrue(all(v["today"] == "multiple_faces" for v in seen.values()), seen)
        finding(self, "F2", all(v["stops"] for v in seen.values()), f"{seen}")

    def test_f3_a_bystander_is_never_measured(self):
        seen = probe_f3()
        self.assertTrue(seen["before"] and all(abs(b - 72) <= 3 for b in seen["before"]), seen)
        bystander = [e for e in seen["after"] if abs(e[1] - 114) <= 5]
        finding(self, "F3", not bystander, f"after the user turned away at 15 s: {seen}")

    def test_f4_text_about_a_second_face_is_true(self):
        promised = "A detected second face or a disconnect stops capture" in (APP/"README.md").read_text()
        stops = "multiple_faces" in follow(lambda t, call: [USER, BEHIND], 4)
        finding(self, "F4", stops or not promised, f"README promises a stop: {promised}. A small second face stops capture: {stops}")

    def test_f6_nothing_survives_a_new_epoch(self):
        seen = probe_f6(40)
        self.assertGreater(seen["epochs"], 80)
        finding(self, "F6", not seen["broken"], f"{seen['epochs']} epochs, {seen['accepted_frames']} accepted frames, broken: {seen['broken'][:4]}")

    def test_f7_reset_forgets_the_clock(self):
        from mac_app.face_lock import PrimaryFaceLock
        lock = PrimaryFaceLock()
        lock.step(50., [])
        lock.reset()
        try:
            lock.step(10., [])
            seen = "starts again"
        except ValueError as error:
            seen = f"ValueError: {error}"
        finding(self, "F7", seen == "starts again", seen)

    def test_f8_broken_boxes(self):
        errors, locks = probe_f8()
        finding(self, "F8", not errors and not locks, f"exceptions {errors}, locks {locks}")

    def test_f9_a_face_near_the_edge(self):
        new, today = probe_f9(4)
        self.assertNotIn("face", today)
        finding(self, "F9", "face" not in new, f"new: {new}, today: {today}")


class HiddenSwap(unittest.TestCase):
    """Apart from the others, since the private model's runtime needs memory of its own."""

    def test_f5_a_swap_within_one_missed_detection(self):
        table = probe_f5(1)
        finding(self, "F5", not any(map(sum, table.values())), f"numbers of A more than 1 s after the swap: {table}")


# ---------------------------------------------------------------- Short windows

def watch(x):
    """Region colours through the shipped decoder and the new guard: the numbers of both, and windows judged."""
    from macpulse.pos_decoder import POSDecoder
    from mac_app import short_window_pos as swp
    decoder, judged, real = colour_decoder(POSDecoder), [0], swp.evaluate_a10c_batch
    guard = swp.ShortWindowPOSGuard(decoder)
    picture, new, today, last, inner = SimpleNamespace(cut=False), [], [], 0, 0

    def counted(*args, **kwargs):
        verdict = real(*args, **kwargs)
        judged[0] += verdict is not None and verdict.reason != "defer_shipped_full"
        return verdict

    with patch.object(swp, "evaluate_a10c_batch", counted):
        for i, picture.colours in enumerate(x):
            r = guard.push(picture, 100 + i/FPS)
            if r["reading_id"] > last:
                last = r["reading_id"]
                if r["status"] == "accepted" and r["bpm"] is not None:
                    new.append((r["window_end"] - 100, r["bpm"], r))
            q = decoder.reading  # Today's answer for the same frames.
            if q["reading_id"] > inner:
                inner = q["reading_id"]
                if q["status"] == "accepted" and q["bpm"] is not None:
                    today.append((q["window_end"] - 100, q["bpm"], q))
    return SimpleNamespace(new=new, today=today, judged=judged[0])


def truth(rates, end, seconds):
    return float(rates[max(0, round((end - seconds)*FPS)):round(end*FPS)].mean())


def unflagged(seen):
    """Numbers that today's app would not show and that carry no flag."""
    full = {(round(end, 3), bpm) for end, bpm, _ in seen.today}
    return sum((round(end, 3), bpm) not in full and not (r.get("provisional") and (r.get("early") or r.get("masked"))
               and bool(r.get("early")) == (r["window_end"] - r["window_start"] < 19.95)) for end, bpm, r in seen.new)


def live(seed, seconds=30):
    rng = np.random.default_rng([seed, 0])
    rates = wander(rng.uniform(60, 110), seconds, rng)
    return rng, rates, person(rng, seconds, rates) + grain(rng, seconds*FPS)


def smooth(x, k):
    return np.apply_along_axis(lambda v: np.convolve(v, np.ones(k)/k, "same"), 0, x)


def photo_noise(kind, seed, seconds=30):
    """W1: no pulse at all."""
    rng, n = np.random.default_rng([42100, len(kind), seed]), seconds*FPS
    x = person(rng, seconds)
    if kind == "white":
        return x + grain(rng, n, rng.uniform(.2, .6))
    if kind == "smoothed":
        share = rng.uniform(.3, .7)
        mix = math.sqrt(share)*rng.normal(size=(n, 1, 3)) + math.sqrt(1 - share)*rng.normal(size=(n, 3, 3))
        mix = smooth(mix.reshape(n, -1), int(rng.integers(5, 10))).reshape(n, 3, 3)
        return x + mix/mix.std()*rng.uniform(.2, .6) + rng.normal(0, .08, (n, 3, 3))
    every, step = int(rng.integers(15, 60)), rng.uniform(.1, .4)  # A photo as a video codec sends it.
    jumps = rng.normal(0, step, (n//every + 1, 3, 3))
    fade = np.exp(-(np.arange(n) % every)/rng.uniform(3, 12))
    return x + jumps[np.arange(n)//every]*fade[:, None, None] + grain(rng, n, rng.uniform(.03, .12), .15)


def rhythm(seed, seconds=40):
    """W2: noise that swings near one rate but forgets its phase after about a second."""
    rng, n = np.random.default_rng([42200, seed]), seconds*FPS
    keep, turn = math.exp(-1/(rng.uniform(.7, 2.2)*FPS)), 2*math.pi*rng.uniform(55, 130)/60/FPS
    kick = rng.normal(size=(n + 200, 4)) + 1j*rng.normal(size=(n + 200, 4))
    z, state = np.empty((n + 200, 4), complex), np.zeros(4, complex)
    for i in range(n + 200):
        state = keep*np.exp(1j*turn)*state + kick[i]
        z[i] = state
    z = z[200:].real/z[200:].real.std(0)
    share = rng.uniform(.4, .8)
    wave = math.sqrt(share)*z[:, :1] + math.sqrt(1 - share)*z[:, 1:]
    colour = np.array([rng.uniform(0, .6), 1., rng.uniform(0, .6)])
    return person(rng, seconds) + wave[:, :, None]*colour*rng.uniform(.3, .9) + grain(rng, n)


def lamp(seed, seconds=40):
    """W3: a photo under a light that pulses."""
    rng, n = np.random.default_rng([42300, seed]), seconds*FPS
    wave = np.sin(2*np.pi*rng.uniform(.9, 2.2)*np.arange(n)/FPS + rng.uniform(0, 6.28))
    tint, place = 1 + rng.uniform(-.15, .15, 3), rng.uniform(.5, 1.5, 3)
    return person(rng, seconds)*(1 + rng.uniform(.002, .015)*wave[:, None, None]*place[:, None]*tint) + grain(rng, n)


def sway(seed, seconds=40):
    """W4: a live face whose shading follows the head."""
    rng = np.random.default_rng([42400, seed])
    rates = wander(rng.uniform(60, 110), seconds, rng)
    phase = 2*np.pi*np.cumsum(rng.uniform(.25, 1.2)*(1 + .03*smooth(rng.normal(size=(seconds*FPS, 1)), 45)[:, 0]*6))/FPS
    wave = sum(a*np.sin(k*phase + rng.uniform(0, 6.28)) for k, a in ((1, 1), (2, rng.uniform(.2, .6)), (3, rng.uniform(.1, .3))))
    place, tint = rng.uniform(-1, 1, 3), 1 + rng.uniform(-.1, .1, 3)
    x = person(rng, seconds, rates)*(1 + rng.uniform(.003, .02)*wave[:, None, None]*place[:, None]*tint)
    return rates, x + grain(rng, seconds*FPS)


def balance(rng, n, times, size):
    """White-balance steps: red up and blue down or the other way, within one to four frames."""
    level, way = np.zeros(n), rng.choice([-1, 1])
    for at in times:
        k = int(at*FPS)
        level += way*np.clip((np.arange(n) - k + 1)/rng.integers(1, 5), 0, 1)
        way = -way
    return 1 + level[:, None, None]*np.array([size, 0, -size*rng.uniform(.5, 1)])


def balance_photo(kind, seed, seconds=30):
    """W5: a photo with one step, or with steps all the time."""
    rng, n = np.random.default_rng([42500, len(kind), seed]), seconds*FPS
    if kind == "one step":
        times, size = [rng.uniform(4, 26)], rng.uniform(.03, .10)
    else:
        times, size = np.cumsum(np.full(80, rng.uniform(.4, 1.1))), rng.uniform(.03, .06)
    return person(rng, seconds)*balance(rng, n, [t for t in times if t < seconds], size) + grain(rng, n)


def swap(seed, gap, skin):
    """W7 to W9: B takes A's place in the same box without a missed detection."""
    rng = np.random.default_rng([42700, int(gap[0]*10), int(skin[0]*1000), seed])
    at = (12, 25)[seed % 2]
    total = at + 20
    a = rng.uniform(62, 95)
    options = [b for b in (a + rng.uniform(*gap), a - rng.uniform(*gap)) if 56 <= b <= 150]
    b = None if gap[0] >= 16 and seed % 3 == 2 else float(rng.choice(options))
    first = person(rng, total, a)
    ratio = 1 + rng.choice([-1, 1])*rng.uniform(*skin)
    second = person(rng, total, b, skin=SKIN*([ratio, 1, 1] if rng.random() < .5 else [1, 1, ratio]))
    k = at*FPS
    if skin[1] <= .01:  # The same face otherwise: every region as bright as before.
        second = second/second[k:].mean(0)[:, 1:2]*first[:k].mean(0)[:, 1:2]
    x = np.concatenate([first[:k], second[k:]]) + grain(rng, total*FPS)
    return SimpleNamespace(x=x, at=at, a=a, b=b)


def stale(story, found, grace=2.):
    """Seconds in which A's rate is shown for B."""
    return sum(end > story.at + grace and abs(bpm - story.a) <= 2.5 and (story.b is None or abs(bpm - story.b) > 2.5)
               for end, bpm, _ in found)


def glances(seed, seconds=40):
    """W13: a live face with one to three short disturbances."""
    rng, rates, x = live(42600 + seed, seconds)
    n, t = seconds*FPS, np.arange(seconds*FPS)/FPS
    for _ in range(rng.integers(1, 4)):
        at = rng.uniform(4, seconds - 6)
        if rng.random() < .5:
            x = x*balance(rng, n, [at], rng.uniform(.03, .08))
        else:
            bump = np.exp(-.5*((t - at)/rng.uniform(.25, .7))**2)[:, None, None]
            x = x*(1 + bump*rng.uniform(.03, .08)*rng.uniform(.4, 1.4, 3)[:, None]*(1 + rng.uniform(-.2, .2, 3)))
    return rates, x


FLAGS = [0, 0]  # W10: numbers checked, numbers without their flag. Filled by every probe below.


def session(x):
    seen = watch(x)
    FLAGS[0] += len(seen.new)
    FLAGS[1] += unflagged(seen)
    return seen


def probe_w0(sessions=24):
    first, errors = [], []
    for s in range(sessions):
        _, rates, x = live(42000 + s)
        seen = session(x)
        first.append(seen.new[0][0] if seen.new else 99.)
        errors += [abs(bpm - truth(rates, end, r["window_end"] - r["window_start"])) for end, bpm, r in seen.new]
    return dict(by_14_s=sum(f <= 14 for f in first)/sessions, median_first=float(np.median(first)), worst_error=max(errors), numbers=len(errors))


def tally(streams):
    """Numbers that the new gate adds, windows it judged, and numbers that today's gate lets through."""
    seen = [session(x) for x in streams]
    return dict(added=sum(bool(r.get("provisional")) for v in seen for _, _, r in v.new), judged=sum(v.judged for v in seen),
                today=sum(len(v.today) for v in seen))


def probe_w1(sessions=24, kinds=("white", "smoothed", "photo")):
    return {kind: tally(photo_noise(kind, s) for s in range(sessions)) for kind in kinds}


def fooled(make, wrong, sessions):
    """Sessions with a wrong number, new against today, and when the first one appears."""
    new, today, first_new, first_today = 0, 0, [], []
    for s in range(sessions):
        rates, x = make(s)
        seen = session(x)
        for found, first in ((seen.new, first_new), (seen.today, first_today)):
            bad = [end for end, bpm, r in found if wrong(rates, end, bpm, r)]
            first += bad[:1]
        new, today = len(first_new), len(first_today)
    middle = lambda v: round(float(np.median(v)), 1) if v else None
    return dict(new=new, today=today, of=sessions, first_new=middle(first_new), first_today=middle(first_today))


def off(rates, end, bpm, r):
    return abs(bpm - truth(rates, end, r["window_end"] - r["window_start"])) > 10


def probe_w2(sessions=24):
    return fooled(lambda s: (None, rhythm(s)), lambda *_: True, sessions)


def probe_w3(sessions=24):
    return fooled(lambda s: (None, lamp(s)), lambda *_: True, sessions)


def probe_w4(sessions=24):
    return fooled(sway, off, sessions)


def probe_w5(sessions=24):
    return {kind: tally(balance_photo(kind, s) for s in range(sessions)) for kind in ("one step", "many steps")}


def probe_w6(sessions=16):
    mean, now, times = [], [], []
    for s in range(sessions):
        rng = np.random.default_rng([42650, s])
        way = 1 if s % 2 else -1
        base = rng.uniform(65, 75) if way > 0 else rng.uniform(90, 100)
        rates = wander(lambda t: base + way*np.minimum(t, 20), 25, rng, .5)
        seen = session(person(rng, 25, rates) + grain(rng, 25*FPS))
        early = [e for e in seen.new if e[2]["early"]]
        times.append(len(early))
        mean += [abs(bpm - truth(rates, end, r["window_end"] - r["window_start"])) for end, bpm, r in early]
        now += [abs(bpm - rates[min(len(rates) - 1, int(end*FPS) - 1)]) for end, bpm, r in early]
    return dict(numbers=len(mean), sessions_with=sum(map(bool, times)), of=sessions, worst_mean=max(mean, default=0), worst_now=max(now, default=0),
                median_now=float(np.median(now)) if now else None)


def probe_swap(gap, skin, sessions):
    rows = []
    for s in range(sessions):
        story = swap(s, gap, skin)
        seen = session(story.x)
        rows.append((story.at, stale(story, seen.new), stale(story, seen.today)))
    return {at: dict(sessions=sum(r[0] == at for r in rows), new=[r[1] for r in rows if r[0] == at], today=[r[2] for r in rows if r[0] == at])
            for at in (12, 25)}


def probe_w7(sessions=36):
    return probe_swap((16., 40.), (.04, .10), sessions)


def probe_w8(sessions=24):
    return probe_swap((6., 15.), (.04, .10), sessions)


def probe_w9(sessions=24):
    return probe_swap((16.1, 40.), (0., .01), sessions)


def probe_w11(runs=60):
    """Processor time of one evaluation: a clean 10 s window, and the case where all four lengths are tried."""
    from mac_app.short_window_pos import evaluate_a10c_batch
    _, _, x = live(42900)
    n = 21*FPS
    bad = x[:n]*balance(np.random.default_rng(1), n, [20.2], .06)
    table = {}
    for name, data, end in (("10 s, clean", x[:300], 10.), ("all four lengths", bad, 21.)):
        batch = [(i/FPS, c, set()) for i, c in enumerate(data)]
        spent = []
        for _ in range(runs):
            start = time.process_time()
            evaluate_a10c_batch(batch, end)
            spent.append(time.process_time() - start)
        table[name] = dict(median_ms=1000*float(np.median(spent)), p99_ms=1000*float(np.percentile(spent, 99)))
    return table


def probe_w13(sessions=24):
    added = wrong = 0
    first = []
    for s in range(sessions):
        rates, x = glances(s)
        seen = session(x)
        full = {round(end, 3) for end, _, _ in seen.today}
        extra = [e for e in seen.new if round(e[0], 3) not in full]
        added += len(extra)
        wrong += sum(off(rates, *e) for e in extra)
        first.append((len(seen.new), len(seen.today)))
    return dict(added=added, wrong=wrong, seconds_with_number=sum(a for a, _ in first), today=sum(b for _, b in first), of=sessions*40)


def probe_w14():
    """A clip of 12 s in a loop, behind the app's own replay guard."""
    from macpulse.pos_decoder import POSDecoder
    from mac_app.capture import RepeatGuard
    from mac_app.short_window_pos import ShortWindowPOSGuard
    _, _, clip = live(42950, 12)
    counts = {}
    for name in ("new", "today"):
        decoder = colour_decoder(POSDecoder)
        guard, sent = RepeatGuard(ShortWindowPOSGuard(decoder) if name == "new" else decoder), []
        for i in range(60*FPS):
            picture = np.zeros((8, 8, 3), np.uint8).view(Frame)
            k = i % len(clip)
            picture[0, 0], picture.colours = (k % 251, k//251, 1), clip[k]
            sent.append(dict(result=guard.push(picture, 100 + i/FPS)))
        counts[name] = [(round(end, 1), bpm) for end, bpm, _ in numbers(sent)]
    return counts


# ---------------------------------------------------------------- Dashboard, comparison and exports

class Desk:
    """The real dashboard on a clock of its own. The worker's messages come from capture.run."""

    def __init__(self, test, *, public=True, trace=False):
        from PySide6.QtWidgets import QApplication
        from mac_app import app as module
        from mac_app.app import Dashboard
        self.clock, self.app = 100., QApplication.instance() or QApplication([])
        for name, tell in (("monotonic", lambda: self.clock), ("time", lambda: 1.8e9 + self.clock)):
            patcher = patch.object(module.time, name, tell)
            patcher.start()
            test.addCleanup(patcher.stop)
        patcher = patch.object(module, "QProcess", lambda parent: Mock())
        patcher.start()
        test.addCleanup(patcher.stop)
        self.ui = ui = Dashboard(public=public)
        test.addCleanup(ui.close)
        ui.timer.stop()
        ui.synthetic = True
        ui.devices.clear()
        ui.devices.addItem("Synthetic", "cam-1")
        if trace:
            ui.arm_trace("Mac webcam", False)
        self.watch = None
        ui.toggle()
        test.assertIsNotNone(ui.proc)

    def show(self, meta, delay=.02):
        """One message from the worker, `delay` seconds after its picture was taken."""
        while self.ui.last_frame and meta["time"] - self.ui.last_frame > .5 and self.ui.proc:
            self.show(dict(time=self.ui.last_frame + .4, result=self.last), delay)  # The camera never pauses.
        self.last, self.clock = meta["result"], meta["time"] + delay
        self.ui.accept(dict(meta, w=2, h=2), bytes(12))
        if self.watch and self.ui.proc:
            self.watch(self.clock)

    def stop(self, after=0.):
        self.clock += after
        self.ui.stop()


def desk_session(parts, *, first=3., seed=46000, today=False):
    """Worker messages for a stretch of (seconds, who). `who` is a rate, or None for an empty chair."""
    rng = np.random.default_rng(seed)
    total = sum(s for s, _ in parts)
    x, there, begin = np.empty((round(total*FPS), 3, 3)), [], 0.
    for seconds, who in parts:
        a, b = round(begin*FPS), round((begin + seconds)*FPS)
        x[a:b] = person(rng, seconds, who)[:b-a] if who else SKIN
        there.append((begin, begin + seconds, bool(who)))
        begin += seconds
    x += grain(rng, len(x))
    board = np.zeros((HIGH, WIDE, 3), np.uint8).view(Frame)

    def frames():
        for i in range(len(x)):
            board[0, 0], board.colours = (i % 251, i//251, 5), x[i]
            yield 100 + first + i/FPS, board

    from macpulse.pos_decoder import POSDecoder
    seen = lambda t, call: [USER] if any(a <= t - first < b and yes for a, b, yes in there) else []
    sent = capture_run(frames(), Boxes(seen), decoder=lambda: colour_decoder(POSDecoder), lock=not today, short=not today)
    return [m for m in sent if "result" in m]


PARTS = ("fresh_reading_seconds", "warmup_seconds", "camera_loss_seconds", "missed_detection_seconds",
         "lost_frame_seconds", "quality_abstention_seconds", "unavailable_seconds")


def reading(end, bpm, seconds=20, *, index=1, flags=True, **more):
    """A decoder result as ShortWindowPOSGuard sends it."""
    early, masked = seconds < 20, bool(more.pop("masked", False))
    r = dict(reading_id=index, window_start=end - seconds, window_end=end, bpm=float(bpm), status="accepted", progress=1.,
             rois=[], trace=[], scores=[], bpm_axis=[], quality=.4, window_seconds=seconds, **more)
    return dict(r, early=early, masked=masked, provisional=early or masked) if flags else r


@unittest.skipUnless(sys.platform == "darwin", "the dashboard is a Mac app")
class Ledger(unittest.TestCase):
    def worked(self, trace, today=False, first=14.):
        """3 s until the first picture, 14 s measured, 4 s without a face, 12 s measured, Stop."""
        desk = Desk(self, trace=trace)
        for meta in desk_session([(first, 75), (4., None), (12., 75)], today=today):
            desk.show(meta)
        self.assertIsNotNone(desk.ui.proc, desk.ui.note)
        desk.stop()
        return desk.ui

    def test_l1_session_card_adds_up(self):
        def card(today):
            ui = self.worked(False, today)
            q = ui.quality_summary().to_dict()
            return sum(q[k] for k in PARTS), ui.elapsed, q["missed_detection_seconds"]
        parts, timer, missed = card(True)  # The released path keeps the promise.
        self.assertTrue(abs(parts - timer) <= .6 and missed >= 3, (parts, timer, missed))
        seen = f"today {parts:.1f} of {timer:.1f} s with {missed:.1f} s without a face"
        parts, timer, missed = card(False)
        finding(self, "L1", abs(parts - timer) <= .6 and missed >= 3,
                f"the card shows {parts:.1f} of {timer:.1f} s with {missed:.1f} s without a face, {seen}")

    def test_l2_exported_trace_adds_up(self):
        from mac_app.comparison import snapshot

        def export(today):
            # The released app needs 20 s before it has a window to export.
            saved = json.loads(snapshot(self.worked(True, today, 22. if today else 14.).session, public=True))["capture"]
            return sum(saved[k] for k in PARTS), saved["end_s"] - saved["start_s"], saved["missed_detection_seconds"]
        parts, length, missed = export(True)
        self.assertTrue(abs(parts - length) <= .6 and missed >= 3, (parts, length, missed))
        parts, length, missed = export(False)
        desk = Desk(self, trace=True)  # Added later: a real second face ends the session.
        for meta in desk_session([(24., 75)]):
            desk.show(meta)
        desk.show(dict(time=meta["time"] + .03, face_lock=dict(identity_epoch=9, epoch_reset=True),
                       result=dict(status="multiple_faces", bpm=None, reading_id=99, window_end=None, rois=[])))
        self.assertIsNone(desk.ui.proc)
        saved = json.loads(snapshot(desk.ui.session, public=True))["capture"]
        left, whole = sum(saved[k] for k in PARTS), saved["end_s"] - saved["start_s"]
        finding(self, "L2", abs(parts - length) <= .6 and missed >= 3 and abs(left - whole) <= .6,
                f"the JSON covers {length:.1f} s, its parts add up to {parts:.1f} s with {missed:.1f} s without a face. "
                f"After a stop for a second face they add up to {left:.1f} of {whole:.1f} s")

    def test_l3_early_numbers_enter_no_comparison(self):
        from mac_app.comparison import snapshot
        from mac_app.session import TYPED
        desk = Desk(self, trace=True)
        ui, zero = desk.ui, 1.8e9
        ui.profile = Mock()
        base = 130.
        early = [reading(base, 74, 10, index=1), reading(base + 1, 74, 12, index=2), reading(base + 2, 74, 20, index=3, masked=True)]
        for r in early:
            desk.show(dict(time=r["window_end"], result=r))
        said = [ui.session.pair(zero + base - .5, 90, "Relay"), ui.session.pair(zero + base + .5, 90, TYPED),
                ui.session.pair(zero + base + 1.5, 90, "CSV"), ui.session.pair(zero + base + 1.5, 95, "Relay"),
                ui.session.pair(zero + base + 2.5, 90, "Relay")]  # The last one waits for the next window.
        with tempfile.TemporaryDirectory() as folder:
            from mac_app.session import utc
            path = Path(folder)/"watch.csv"
            path.write_text("timestamp_utc,bpm\n" + "".join(f"{utc(zero + base + d)},90\n" for d in (-.4, .6, 1.6)))
            loaded = ui.session.load(path)
            ui.session.export(Path(folder)/"pairs.csv")
            exported = (Path(folder)/"pairs.csv").read_text().count("\n") - 1
        clean = (ui.session.stats()[0] == 0 and not ui.session.pairs and ui.session.usable == 0 and ui._last_display is None
                 and not ui.profile.observe.called and loaded[0] == 0 and exported == 0 and ui.previous_estimate() is None)
        full = reading(base + 3, 74, index=4)
        desk.show(dict(time=full["window_end"], result=full))
        after = ui.session.pair(zero + base + 2.5, 90, "Relay")
        self.assertEqual((after, ui.session.stats()[0], ui.session.usable, ui.profile.observe.call_count), ("Paired", 1, 1, 1))
        rows = json.loads(snapshot(ui.session, public=True))["windows"]
        marked = [w["provisional"] for w in rows] == [True, True, True, False]
        finding(self, "L3", clean and marked, f"early numbers: {said}, CSV {loaded}, exported {exported}, marked in the trace {marked}")

    def test_l4_lost_flags(self):
        from mac_app.session import Session
        s = Session()
        row = s.append(reading(130, 74, 12, flags=False), 0)
        finding(self, "L4", row.is_early_or_masked, f"a 12 s window without flags counts as full: usable {s.usable}, pairs: {s.pair(129.5, 80, 'Relay')}")

    def test_l5_the_trace_explains_early_windows(self):
        from mac_app.comparison import snapshot
        desk = Desk(self, trace=True)
        r = reading(130, 74, 10)
        desk.show(dict(time=130., result=r))
        saved, text = json.loads(snapshot(desk.ui.session, public=True)), (APP/"README.md").read_text()
        about = text[text.index("Schema 1 records"):][:1500] if "Schema 1 records" in text else text
        told = saved["schema_version"] > 1 or "provisional" in about.split("A null `watch`")[0] or "early" in about.lower()
        r = reading(131, 74, 12, index=2)  # Added later: a longer window can start before the first one.
        desk.show(dict(time=131., result=r))
        starts = [w["start_s"] for w in json.loads(snapshot(desk.ui.session, public=True))["windows"]]
        finding(self, "L5", told, f"schema {saved['schema_version']}, new fields {sorted(set(saved['windows'][0]) & {'early', 'masked', 'provisional', 'window_seconds'})}, "
                f"README explains them: {told}. Starts of the first windows: {starts}")

    def test_l6_a_new_person_does_not_join_the_old_pairs(self):
        from mac_app.comparison import snapshot
        desk = Desk(self, trace=True)
        ui = desk.ui
        ui.receiver = Mock(status="connected")
        beat = [0.]

        def watch(now):  # A walks away with the Watch. The phone keeps sending A's 72 BPM.
            ui.receiver.poll.return_value = [(1.8e9 + now - .3, 72.)] if now - beat[0] >= 5 else []
            beat[0] = now if now - beat[0] >= 5 else beat[0]
            ui.tick()
        desk.watch = watch
        for meta in desk_session([(24., 72), (2., None), (32., 108)], seed=46100):
            desk.show(meta)
        self.assertIsNotNone(ui.proc, ui.note)
        ui.receiver = None
        desk.stop()
        mixed = [w for w in ui.session.pairs if w.start - 1.8e9 > 127 and abs(w.camera - 108) < 5]
        saved = snapshot(ui.session, public=True)
        marked = any(word in saved for word in ("identity", "epoch", "person"))
        n, mae, _ = ui.session.stats()
        finding(self, "L6", not mixed or marked, f"{len(mixed)} of {n} pairs join B's face with A's Watch, MAE {mae or 0:.0f} BPM, change marked in the trace: {marked}")

    def test_l7_personalize_and_a_new_person(self):
        from mac_app import profile_ui
        self.assertTrue(profile_ui.PAUSED)
        desk = Desk(self, public=False)
        ui, profile = desk.ui, Mock()
        ui.profile = profile
        desk.show(dict(time=125., result=reading(125, 72, index=1), face_lock=dict(identity_epoch=1, epoch_reset=False)))
        desk.show(dict(time=125.4, result=dict(status="face", bpm=None, reading_id=1, window_end=None, rois=[]), face_lock=dict(identity_epoch=2, epoch_reset=True)))
        for i in range(1, 60):
            desk.show(dict(time=125.4 + .4*i, result=dict(status="collecting", bpm=None, reading_id=1, window_end=None, rois=[])))
        desk.show(dict(time=149.2, result=reading(149, 108, index=2)))
        finding(self, "L7", profile.observe.call_count == 1, f"windows given to one profile across a new epoch: {profile.observe.call_count}. Personalize is paused in both builds")

    def test_l8_camera_name_stays_out_of_exports(self):
        from mac_app.comparison import snapshot
        event = dict(schema_version="1.0", device_id="CANARY-ID", device_name="CANARY-NAME", device_class="built_in", severity="degraded",
                     active_distorting_effects=["studio_light"], should_prompt_video_effects_ui=True, effects={}, cfr={}, uvc_contract={}, avfoundation_lock={})
        desk = Desk(self, trace=True)
        desk.show(dict(time=130., result=reading(130, 74, index=1), isp_guard=event))
        self.assertIn("Studio Light", desk.ui.isp_hint() or "")
        desk.ui.session.pair(1.8e9 + 129.5, 80, "Relay")
        with tempfile.TemporaryDirectory() as folder:
            desk.ui.session.export(Path(folder)/"pairs.csv")
            table = (Path(folder)/"pairs.csv").read_text()
        desk.stop()
        everything = snapshot(desk.ui.session, public=True) + table + repr(desk.ui.quality_summary().to_dict()) + desk.ui.note
        finding(self, "L8", "CANARY" not in everything, "camera name or ID in an export" if "CANARY" in everything else "not in trace, CSV, summary or note")

    def test_l9_studio_light_is_marked(self):
        from mac_app.comparison import snapshot
        desk = Desk(self, trace=True)
        event = dict(schema_version="1.0", device_class="built_in", severity="degraded", active_distorting_effects=["studio_light"],
                     effects={}, cfr={}, uvc_contract={}, avfoundation_lock={})
        desk.show(dict(time=130., result=reading(130, 74, index=1), isp_guard=event))
        self.assertIn("Studio Light", desk.ui.isp_hint() or "")
        saved = snapshot(desk.ui.session, public=True).lower()
        finding(self, "L9", "studio" in saved or "effect" in saved, "a window measured under Studio Light looks like any other in the trace")

    def test_f1_the_app_stops_and_blames_other_people(self):
        """F1 on screen: one lean, then the message the user sees."""
        for i in range(12):
            seen = follow(lean(np.random.default_rng([41000, 8, i]), .8), 6)
            if "multiple_faces" in seen:
                break
        else:
            self.skipTest("the lock no longer reports several people")
        desk = Desk(self)
        for k, status in enumerate(seen):
            if desk.ui.proc:
                desk.show(dict(time=103 + k/FPS, result=dict(status=status, bpm=None, reading_id=0, window_end=None, rois=[], progress=0.)))
        self.assertIsNone(desk.ui.proc)
        self.assertIn("Multiple faces detected. Paused for privacy", desk.ui.note)


# ---------------------------------------------------------------- Small checks of text and packaging

STATUS = dict(
    schema_version="1.0", device_id="a", device_name="b", device_class="built_in", severity="ok", active_distorting_effects=[],
    should_prompt_video_effects_ui=False, system_ui_action=None, user_guidance="", info_plist_hint=None,
    effects=dict(center_stage_disabled_programmatically=True), cfr=dict(applied_fps=30.0, is_locked=True, strategy="min_max_frame_duration"),
    uvc_contract=dict(uvc_control_eligible=False, known_profile_name=None, hardware_awb_lock_guaranteed=False, lock_sequence=[]),
    avfoundation_lock={})


def probe_s8(documents=5000):
    from mac_app.isp_guard_bridge import evaluate_isp_guard_event, quiet_effects_hint
    odd = [None, True, 0, -1, 1e308, math.nan, "", "x", "degraded", [], ["studio_light"], [[]], {}, {"a": 1}]
    rng, raised, claims = random.Random(8), {}, 0
    for _ in range(documents):
        event = json.loads(json.dumps(STATUS))
        for _ in range(rng.randint(1, 3)):
            place = rng.choice([event] + [v for v in event.values() if isinstance(v, dict) and v])
            key = rng.choice(list(place))
            if rng.random() < .2:
                del place[key]
            else:
                place[key] = rng.choice(odd)
            if not event:
                break
        try:
            state = evaluate_isp_guard_event(event)
            quiet_effects_hint(state)
            claims += state.hardware_awb_lock_claimed
        except Exception as error:
            raised[type(error).__name__] = raised.get(type(error).__name__, 0) + 1
    return raised, claims


def imports(entry):
    """Every module of this repository that an entry point reaches, and the outside packages they name."""
    todo, local, outside = [entry], set(), set()
    while todo:
        name = todo.pop()
        path = REPO/(name.replace(".", "/") + ".py")
        if name in local or not path.exists():
            continue
        local.add(name)
        parent = name.rsplit(".", 1)[0]
        for node in ast.walk(ast.parse(path.read_text())):
            found = []
            if isinstance(node, ast.Import):
                found = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = (parent if node.level else "") + ("." if node.level and node.module else "") + (node.module or "")
                found = [base] + [f"{base}.{a.name}" for a in node.names]
            for item in found:
                if (REPO/(item.replace(".", "/") + ".py")).exists():
                    todo.append(item)
                elif item.split(".")[0] not in ("mac_app", "macpulse", "calibration"):
                    outside.add(item.split(".")[0])
    return local, {p for p in outside if p not in sys.stdlib_module_names}


class Packaging(unittest.TestCase):
    def test_s6_exported_functions(self):
        names = {n for p in APP.glob("Camera*.swift") for n in re.findall(r'@_cdecl\("([^"]+)"\)', p.read_text())}
        extra = names - {"pulse_devices", "pulse_auth_status", "pulse_open", "pulse_read", "pulse_isp_status", "pulse_close"}
        finding(self, "S6", not extra, f"unused in the app but exported: {sorted(extra)}")

    def test_s8_damaged_status_documents(self):
        raised, claims = probe_s8()
        self.assertEqual(claims, 0)
        finding(self, "S8", not raised, f"exceptions in 5,000 documents: {raised}")

    def test_p1_portability(self):
        done = subprocess.run([sys.executable, "-m", "mac_app.portability", "--source", "."], cwd=REPO, capture_output=True, text=True)
        finding(self, "P1", done.returncode == 0 and "0 errors, 0 warnings" in done.stdout, done.stdout.strip()[-200:])

    def test_p3_one_version(self):
        text = {name: (APP/name).read_text() for name in ("Public.spec", "updater.py", "public_audit.py", "README.md", "README-First-Run.txt")}
        found = dict(
            bundle=re.search(r'"CFBundleShortVersionString": "([\d.]+)"', text["Public.spec"])[1],
            build=re.search(r'"CFBundleVersion": "([\d.]+)"', text["Public.spec"])[1],
            updater=re.search(r'^VERSION = "([\d.]+)"', text["updater.py"], re.M)[1],
            audit=re.search(r'CFBundleShortVersionString"\) != "([\d.]+)"', text["public_audit.py"])[1],
            readme=re.search(r"Public release ([\d.]+)", text["README.md"])[1],
            first_run=re.search(r"MirrXor ([\d.]+)", text["README-First-Run.txt"])[1])
        newer = all(tuple(map(int, v.split("."))) > (0, 4, 1) for v in found.values())
        finding(self, "P3", len(set(found.values())) == 1 and newer, f"{found}. 0.4.1 is already released")

    def test_p4_everything_is_bundled(self):
        new = {"mac_app.face_lock", "mac_app.short_window_pos", "mac_app.isp_guard_bridge"}
        needed = {"PySide6", "numpy", "cv2", "cryptography", "mlx", "safetensors"}
        problems = []
        for entry, spec in (("mac_app.public_main", "Public.spec"), ("mac_app.__main__", "Pulse.spec")):
            left_out = set(ast.literal_eval(re.search(r"excludes=(\[.*?\])", (APP/spec).read_text(), re.S)[1]))
            if not new <= imports(entry)[0]:
                problems.append(f"{entry} misses {sorted(new - imports(entry)[0])}")
            for name in new:
                if imports(name)[0] & left_out:
                    problems.append(f"{name} needs excluded {sorted(imports(name)[0] & left_out)}")
        for name in new | {"mac_app.app", "mac_app.capture"}:
            if imports(name)[1] - needed:
                problems.append(f"{name} needs {sorted(imports(name)[1] - needed)}")
        finding(self, "P4", not problems, f"{problems or 'both entry points reach the three new modules, no new package'}")

    def test_p5_no_new_permission(self):
        allowed = {"NSCameraUsageDescription", "NSCameraUseContinuityCameraDeviceType", "NSCameraReactionEffectGesturesEnabledDefault",
                   "NSLocalNetworkUsageDescription", "NSHighResolutionCapable"}
        keys = {k for spec in ("Public.spec", "Pulse.spec") for k in re.findall(r'"(NS\w+)"', (APP/spec).read_text())}
        swift = "".join(p.read_text() for p in APP.glob("Camera*.swift"))
        sound = [w for w in ("AVCaptureAudio", "mediaType: .audio", "for: .audio", "AVAudio", "requestRecordPermission") if w in swift]
        closed = "(deny device-camera device-microphone)" in (APP/"offline.sb").read_text()
        finding(self, "P5", keys <= allowed and not sound and closed, f"new keys {sorted(keys - allowed)}, sound {sound}, sandbox closes both {closed}")

    def test_p6_promises_kept(self):
        from mac_app import profile_ui
        spec, app = (APP/"Public.spec").read_text(), (APP/"app.py").read_text()
        kept = dict(paused=profile_ui.PAUSED is True, hidden="self.train.hide()" in app, name=spec.count('"MirrXor"') >= 4,
                    blood="Built by Blood" in (APP/"charts.py").read_text(), sha="SHA-256 mismatch" in (APP/"updater.py").read_text())
        finding(self, "P6", all(kept.values()), f"{kept}")

    def test_p7_check_on_people_before_default_on(self):
        import inspect
        from mac_app import capture
        on = inspect.signature(capture.run).parameters["short_window_pos"].default is True
        record = "Consented check of short windows" in (REPO/"docs/mac-camera-preflight.md").read_text()
        finding(self, "P7", record or not on, f"on by default: {on}. Section 'Consented check of short windows' in docs/mac-camera-preflight.md: {record}")

    def test_p9_text_knows_the_early_number(self):
        text = {name: (APP/name).read_text() for name in ("README.md", "README-First-Run.txt")}
        known = {name: bool(re.search(r"\b10[ -]s|10 seconds|\bearly\b", t.split("## Offline portability")[0], re.I)) for name, t in text.items()}
        finding(self, "P9", all(known.values()), f"mentions the 10 s number: {known}")

    @unittest.skipIf(GATE or not PLAN.exists(), "only for the audited commit")
    def test_p10_reviewed_files_are_unchanged(self):
        plan = PLAN.read_text().split("## 9. Reviewed files")[1]
        listed = dict((n, h) for n, h in re.findall(r"^\| `([^`]+)` \| `([0-9a-f]{64})` \|", plan, re.M))
        listed.update((n, h) for h, n in re.findall(r"^([0-9a-f]{64})  (\S+)$", plan, re.M))
        changed = [n for n, h in listed.items()
                   if hashlib.sha256(((REPO if "/" in n else APP)/n).read_bytes()).hexdigest() != h]
        self.assertGreater(len(listed), 60)
        finding(self, "P10", not changed, f"{len(listed)} files compared, changed: {changed}")


class ShortWindows(unittest.TestCase):
    def test_w0_live_faces_are_read(self):
        seen = probe_w0(5)
        finding(self, "W0", seen["by_14_s"] >= .9 and seen["worst_error"] <= 5, f"{seen}")

    def test_w1_noise_without_a_pulse(self):
        table = probe_w1(10)
        finding(self, "W1", all(v["added"] <= .01*v["judged"] for v in table.values()), f"{table}")

    def test_w2_noise_with_a_rhythm(self):
        seen = probe_w2(6)
        finding(self, "W2", seen["new"] - seen["today"] <= .1*seen["of"], f"{seen}")

    def test_w3_pulsing_light(self):
        seen = probe_w3(6)
        finding(self, "W3", seen["new"] - seen["today"] <= .1*seen["of"], f"{seen}")

    def test_w4_head_sway(self):
        seen = probe_w4(6)
        finding(self, "W4", seen["new"] - seen["today"] <= .1*seen["of"], f"{seen}")

    def test_w5_white_balance_on_a_photo(self):
        table = probe_w5(5)
        finding(self, "W5", not any(v["added"] for v in table.values()), f"{table}")

    def test_w6_heart_rate_on_the_move(self):
        seen = probe_w6(8)
        self.assertGreater(seen["numbers"], 20)
        finding(self, "W6", seen["worst_mean"] <= 5 and seen["worst_now"] <= 10, f"{seen}")

    def test_w7_swap_with_other_skin_and_rate(self):
        seen = probe_w7(8)
        finding(self, "W7", not any(sum(v["new"]) for v in seen.values()), f"{seen}")

    def test_w8_swap_with_a_similar_rate(self):
        seen = probe_w8(8)
        new, today = (sum(map(bool, seen[12][k] + seen[25][k])) for k in ("new", "today"))
        finding(self, "W8", new <= today, f"sessions that show A's number for B: {new}, today {today}. {seen}")

    def test_w10_every_added_number_is_flagged(self):
        before = tuple(FLAGS)
        for x in (live(42990)[2], glances(3)[1], swap(1, (6., 15.), (.04, .10)).x):
            session(x)
        checked, missing = FLAGS[0] - before[0], FLAGS[1] - before[1]
        self.assertGreater(checked, 40)
        finding(self, "W10", missing == 0, f"{missing} of {checked} numbers without their flags")

    def test_w11_cost(self):
        table = probe_w11()
        finding(self, "W11", 4*max(v["p99_ms"] for v in table.values()) < 300, f"{table}")

    def test_w13_glances(self):
        seen = probe_w13(6)
        self.assertGreater(seen["added"], 20)
        finding(self, "W13", seen["wrong"] <= .02*seen["added"], f"{seen}")

    def test_w14_a_short_loop(self):
        seen = probe_w14()
        self.assertFalse(seen["today"])
        finding(self, "W14", not seen["new"], f"a 12 s clip in a loop shows {seen['new']}")


def tables(rows):
    """Print the full tables of the report. Without a name: all of them."""
    probes = {name[6:].upper(): f for name, f in globals().items() if re.fullmatch(r"probe_[a-z]\d+r?", name)}
    for row in rows or probes:
        name, _, part = row.partition(":")
        if name not in probes:
            sys.exit(f"No table {name}. There are: {' '.join(probes)}")
        start = time.process_time()
        result = probes[name](kinds=(part,)) if part else probes[name]()
        print(f"{row}  {result}  [{time.process_time() - start:.0f} s]", flush=True)
    print(f"W10  {FLAGS[1]} of {FLAGS[0]} numbers without their flags")


if __name__ == "__main__":
    tables(sys.argv[1:])
