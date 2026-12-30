// Stand-ins for the camera classes and the clock, for test_camera_bridge.py only.
// A type declared in the same module hides the imported one, so Camera.swift is compiled
// unchanged and uses these. Nothing here can find, open or prompt for a camera.
import AVFoundation
import Foundation

enum Fake {
    static var wall = 0.0, uptime = 0.0
    static var session: AVCaptureSession?
    static var outputs: [AVCaptureVideoDataOutput] = []  // Every output so far, oldest first.
    static let holding = DispatchSemaphore(value: 0), looked = DispatchSemaphore(value: 0)
}

struct Date {
    init() {}
    init(timeIntervalSinceNow: Double) {}
    var timeIntervalSince1970: Double { Fake.wall }
}

extension RunLoop {
    func run(until: Date) {}
}

final class ProcessInfo {
    static let processInfo = ProcessInfo()
    var systemUptime: Double {
        if Thread.current.name == "late frame" {
            // The callback holds the lock here. Let the reader look at the clock first, if it
            // does that without waiting for the lock.
            Fake.holding.signal()
            _ = Fake.looked.wait(timeout: .now() + 0.2)
            Fake.uptime += 0.001
            Fake.wall += 0.001
        } else {
            Fake.looked.signal()
        }
        return Fake.uptime
    }
}

public final class AVCaptureDevice: NSObject {
    public enum DeviceType { case builtInWideAngleCamera, external, continuityCamera }
    public enum Position { case unspecified }
    public enum CenterStageControlMode: Int { case user = 0, app = 1, cooperative = 2 }
    public enum SystemUserInterface { case videoEffects }
    public enum WhiteBalanceMode { case locked, autoWhiteBalance, continuousAutoWhiteBalance }
    public enum ExposureMode { case locked, autoExpose, continuousAutoExposure }

    public final class FrameRateRange {
        public var minFrameRate: Double
        public var maxFrameRate: Double
        public var minFrameDuration: CMTime
        public var maxFrameDuration: CMTime

        private static func cmTime(forFPS fps: Double) -> CMTime {
            let rounded = fps.rounded()
            if abs(fps - rounded) < 1e-6 && rounded >= 1.0 && rounded <= 1000.0 {
                return CMTime(value: 1, timescale: CMTimeScale(Int32(rounded)))
            }
            return CMTime(value: 1_000, timescale: CMTimeScale(Int32((fps * 1_000.0).rounded())))
        }

        public init(minFrameRate: Double, maxFrameRate: Double) {
            self.minFrameRate = minFrameRate
            self.maxFrameRate = maxFrameRate
            self.minFrameDuration = Self.cmTime(forFPS: maxFrameRate)
            self.maxFrameDuration = Self.cmTime(forFPS: minFrameRate)
        }

        public init(minFrameDuration: CMTime, maxFrameDuration: CMTime) {
            self.minFrameDuration = minFrameDuration
            self.maxFrameDuration = maxFrameDuration
            self.minFrameRate = Double(maxFrameDuration.timescale) / Double(maxFrameDuration.value)
            self.maxFrameRate = Double(minFrameDuration.timescale) / Double(minFrameDuration.value)
        }

        func contains(_ duration: CMTime) -> Bool {
            CMTimeCompare(duration, minFrameDuration) >= 0 && CMTimeCompare(duration, maxFrameDuration) <= 0
        }
    }

    public final class Format {
        public var videoSupportedFrameRateRanges: [FrameRateRange] = [FrameRateRange(minFrameRate: 15, maxFrameRate: 30)]
        public var isAutoVideoFrameRateSupported = true
    }

    public struct DiscoverySession {
        public init(deviceTypes: [DeviceType], mediaType: AVMediaType, position: Position) {}
        public var devices: [AVCaptureDevice] { all.filter(\.isConnected) }
    }

    public static let wasDisconnectedNotification = Notification.Name("fake.disconnected")
    public static let all = [AVCaptureDevice("cam-1"), AVCaptureDevice("cam-2")]
    public static var centerStageControlMode: CenterStageControlMode = .user
    public static var _centerStageEnabled = true
    public static var illegalCenterStageWrite = false
    public static var isCenterStageEnabled: Bool {
        get { _centerStageEnabled }
        set {
            if centerStageControlMode == .user {
                illegalCenterStageWrite = true
            }
            _centerStageEnabled = newValue
        }
    }
    public static var isStudioLightEnabled = false
    public static var isPortraitEffectEnabled = false
    public static var isBackgroundReplacementEnabled = false
    public static var reactionEffectsEnabled = false
    public static var reactionEffectGesturesEnabled = false
    public static var videoEffectsPromptCount = 0

    public static func showSystemUserInterface(_ systemUserInterface: SystemUserInterface) {
        videoEffectsPromptCount += 1
    }

    public static func authorizationStatus(for: AVMediaType) -> AVAuthorizationStatus { .authorized }
    public static func requestAccess(for: AVMediaType, completionHandler: @escaping (Bool) -> Void) {
        completionHandler(true)
    }

    public let uniqueID: String
    public var localizedName: String { "Synthetic " + uniqueID }
    public var modelID = "AppleH13CamIn"
    public var deviceType: DeviceType = .builtInWideAngleCamera
    public var isContinuityCamera = false
    public var isConnected = true, isSuspended = false
    public var isCenterStageActive: Bool { AVCaptureDevice.isCenterStageEnabled }
    public var isStudioLightActive = false
    public var isPortraitEffectActive = false
    public var isBackgroundReplacementActive = false
    public var reactionEffectsInProgress: [Int] = []
    public var activeFormat = Format()
    public var isAutoVideoFrameRateEnabled = true
    private var _minFrameDuration: CMTime = .invalid
    private var _maxFrameDuration: CMTime = .invalid
    private func validateDuration(_ value: CMTime, _ name: String) {
        if !value.isValid { return }
        if !activeFormat.videoSupportedFrameRateRanges.contains(where: { $0.contains(value) }) {
            NSException(
                name: .invalidArgumentException,
                reason: "\(name) \(value.value)/\(value.timescale) s is outside videoSupportedFrameRateRanges",
                userInfo: nil
            ).raise()
        }
    }
    public var activeVideoMinFrameDuration: CMTime {
        get { _minFrameDuration }
        set { validateDuration(newValue, "activeVideoMinFrameDuration"); _minFrameDuration = newValue }
    }
    public var activeVideoMaxFrameDuration: CMTime {
        get { _maxFrameDuration }
        set { validateDuration(newValue, "activeVideoMaxFrameDuration"); _maxFrameDuration = newValue }
    }
    public var minSupportedLockedVideoFrameDuration: CMTime = .invalid
    public var whiteBalanceMode: WhiteBalanceMode = .continuousAutoWhiteBalance
    public var isAdjustingWhiteBalance = false
    public var exposureMode: ExposureMode = .continuousAutoExposure
    public var isAdjustingExposure = false
    public var lockShouldFail = false
    public var autoVfrWriteCount = 0

    public init(_ id: String) { uniqueID = id }

    public func isWhiteBalanceModeSupported(_ mode: WhiteBalanceMode) -> Bool { false }
    public func isExposureModeSupported(_ mode: ExposureMode) -> Bool { false }
    public func lockForConfiguration() throws {
        if lockShouldFail {
            throw NSError(domain: "FakeCamera", code: 1, userInfo: [NSLocalizedDescriptionKey: "synthetic lock failure"])
        }
    }
    public func unlockForConfiguration() {}
}

public final class AVCaptureDeviceInput {
    public var isLockedVideoFrameDurationSupported = false
    public var activeLockedVideoFrameDuration: CMTime = .invalid
    public init(device: AVCaptureDevice) throws {}
}

final class AVCaptureSession: NSObject {
    enum Preset { case vga640x480, hd1280x720, medium }
    static let wasInterruptedNotification = Notification.Name("fake.interrupted")
    static let runtimeErrorNotification = Notification.Name("fake.error")
    var inputs: [AVCaptureDeviceInput] = [], outputs: [AVCaptureOutput] = []
    var isRunning = false, sessionPreset = Preset.medium
    override init() {
        super.init()
        Fake.session = self
    }
    func beginConfiguration() {}
    func commitConfiguration() {}
    func canSetSessionPreset(_: Preset) -> Bool { true }
    func canAddInput(_: AVCaptureDeviceInput) -> Bool { true }
    func addInput(_ input: AVCaptureDeviceInput) { inputs.append(input) }
    func removeInput(_ input: AVCaptureDeviceInput) { inputs.removeAll { $0 === input } }
    func canAddOutput(_: AVCaptureOutput) -> Bool { true }
    func addOutput(_ output: AVCaptureOutput) {
        outputs.append(output)
        Fake.outputs.append(output as! AVCaptureVideoDataOutput)
    }
    func removeOutput(_ output: AVCaptureOutput) { outputs.removeAll { $0 === output } }
    func startRunning() { isRunning = true }
    func stopRunning() { isRunning = false }
}

@_cdecl("fake_clock")
public func setClock(_ wall: Double, _ uptime: Double) {
    Fake.wall = wall
    Fake.uptime = uptime
}

/// Deliver one BGRA frame the way AVFoundation does. `back` counts sessions, 0 being the newest.
@_cdecl("fake_frame")
public func frame(_ bgra: UnsafePointer<UInt8>, _ w: Int, _ h: Int, _ pts: Double, _ back: Int) {
    var pixels: CVPixelBuffer?
    CVPixelBufferCreate(nil, w, h, kCVPixelFormatType_32BGRA, nil, &pixels)
    CVPixelBufferLockBaseAddress(pixels!, [])
    let row = CVPixelBufferGetBytesPerRow(pixels!)
    for y in 0..<h { memcpy(CVPixelBufferGetBaseAddress(pixels!)! + y*row, bgra + y*w*4, w*4) }
    CVPixelBufferUnlockBaseAddress(pixels!, [])
    var format: CMVideoFormatDescription?
    CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: pixels!, formatDescriptionOut: &format)
    var timing = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: CMTime(seconds: pts, preferredTimescale: 1_000_000),
                                    decodeTimeStamp: .invalid)
    var sample: CMSampleBuffer?
    CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: pixels!, formatDescription: format!,
                                             sampleTiming: &timing, sampleBufferOut: &sample)
    let output = Fake.outputs[Fake.outputs.count - 1 - back]
    output.sampleBufferDelegate!.captureOutput!(output, didOutput: sample!,
                                                from: AVCaptureConnection(inputPorts: [], output: output))
}

/// Read while the callback for this frame already holds the lock.
@_cdecl("fake_late_frame")
public func lateFrame(_ bgra: UnsafePointer<UInt8>, _ w: Int, _ h: Int, _ pts: Double,
                      _ dst: UnsafeMutableRawPointer, _ capacity: Int, _ info: UnsafeMutablePointer<Double>) -> Int32 {
    while Fake.looked.wait(timeout: .now()) == .success {}
    let callback = Thread { frame(bgra, w, h, pts, 0) }
    callback.name = "late frame"
    callback.start()
    _ = Fake.holding.wait(timeout: .now() + 5)
    return readFrame(dst, capacity, info)
}

/// 0 interrupted, 1 runtime error, 2 unplugged, 3 suspended such as by a closed lid,
/// 4 unplugged with no notification, 5 only the notification, 6 plugged in and ready again.
@_cdecl("fake_event")
public func event(_ kind: Int32, _ camera: Int) {
    let device = AVCaptureDevice.all[camera], center = NotificationCenter.default
    switch kind {
    case 0: center.post(name: AVCaptureSession.wasInterruptedNotification, object: Fake.session)
    case 1: center.post(name: AVCaptureSession.runtimeErrorNotification, object: Fake.session)
    case 3: device.isSuspended = true
    case 6: device.isConnected = true; device.isSuspended = false
    default:
        if kind != 5 { device.isConnected = false }
        if kind != 4 { center.post(name: AVCaptureDevice.wasDisconnectedNotification, object: device) }
    }
}

@_cdecl("fake_running")
public func running() -> Bool { Fake.session?.isRunning == true }

@_cdecl("fake_isp_reset")
public func fakeISPReset() {
    AVCaptureDevice.centerStageControlMode = .user
    AVCaptureDevice._centerStageEnabled = true
    AVCaptureDevice.illegalCenterStageWrite = false
    AVCaptureDevice.isStudioLightEnabled = false
    AVCaptureDevice.isPortraitEffectEnabled = false
    AVCaptureDevice.isBackgroundReplacementEnabled = false
    AVCaptureDevice.reactionEffectsEnabled = false
    AVCaptureDevice.reactionEffectGesturesEnabled = false
    AVCaptureDevice.videoEffectsPromptCount = 0
    for dev in AVCaptureDevice.all {
        dev.modelID = "AppleH13CamIn"
        dev.deviceType = .builtInWideAngleCamera
        dev.isContinuityCamera = false
        dev.isStudioLightActive = false
        dev.isPortraitEffectActive = false
        dev.isBackgroundReplacementActive = false
        dev.reactionEffectsInProgress = []
        dev.activeFormat.videoSupportedFrameRateRanges = [
            AVCaptureDevice.FrameRateRange(minFrameRate: 15, maxFrameRate: 30)
        ]
        dev.activeFormat.isAutoVideoFrameRateSupported = true
        dev.isAutoVideoFrameRateEnabled = true
        dev.activeVideoMinFrameDuration = .invalid
        dev.activeVideoMaxFrameDuration = .invalid
        dev.minSupportedLockedVideoFrameDuration = .invalid
        dev.lockShouldFail = false
    }
}

@_cdecl("fake_isp_set_center_stage")
public func fakeISPSetCenterStage(_ modeRaw: Int32, _ enabled: Bool) {
    AVCaptureDevice.centerStageControlMode = AVCaptureDevice.CenterStageControlMode(rawValue: Int(modeRaw)) ?? .user
    AVCaptureDevice._centerStageEnabled = enabled
    AVCaptureDevice.illegalCenterStageWrite = false
}

@_cdecl("fake_isp_set_effects")
public func fakeISPSetEffects(_ camera: Int, _ portrait: Bool, _ studioLight: Bool,
                              _ bgReplace: Bool, _ reactionsCount: Int32) {
    let dev = AVCaptureDevice.all[camera]
    AVCaptureDevice.isPortraitEffectEnabled = portrait
    AVCaptureDevice.isStudioLightEnabled = studioLight
    AVCaptureDevice.isBackgroundReplacementEnabled = bgReplace
    dev.isPortraitEffectActive = portrait
    dev.isStudioLightActive = studioLight
    dev.isBackgroundReplacementActive = bgReplace
    dev.reactionEffectsInProgress = reactionsCount > 0 ? Array(repeating: 1, count: Int(reactionsCount)) : []
}

@_cdecl("fake_isp_set_fps_config")
public func fakeISPSetFpsConfig(_ camera: Int, _ minFps: Double, _ maxFps: Double,
                                _ autoVfrSupported: Bool, _ autoVfrEnabled: Bool, _ lockFail: Bool) {
    let dev = AVCaptureDevice.all[camera]
    dev.activeFormat.videoSupportedFrameRateRanges = [
        AVCaptureDevice.FrameRateRange(minFrameRate: minFps, maxFrameRate: maxFps)
    ]
    dev.activeFormat.isAutoVideoFrameRateSupported = autoVfrSupported
    dev.isAutoVideoFrameRateEnabled = autoVfrEnabled
    dev.lockShouldFail = lockFail
}

@_cdecl("fake_isp_set_discrete_fps_duration")
public func fakeISPSetDiscreteFpsDuration(_ camera: Int, _ value: Int64, _ timescale: Int32) {
    let dev = AVCaptureDevice.all[camera]
    let dur = CMTime(value: CMTimeValue(value), timescale: CMTimeScale(timescale))
    dev.activeFormat.videoSupportedFrameRateRanges = [
        AVCaptureDevice.FrameRateRange(minFrameDuration: dur, maxFrameDuration: dur)
    ]
    dev.activeFormat.isAutoVideoFrameRateSupported = false
    dev.isAutoVideoFrameRateEnabled = false
    dev.lockShouldFail = false
}

@_cdecl("fake_isp_read_device_state")
public func fakeISPReadDeviceState(_ camera: Int, _ buffer: UnsafeMutablePointer<UInt8>, _ capacity: Int) -> Int {
    let dev = AVCaptureDevice.all[camera]
    let modeName: String
    switch AVCaptureDevice.centerStageControlMode {
    case .user: modeName = "user"
    case .app: modeName = "app"
    case .cooperative: modeName = "cooperative"
    }
    let minValid = dev.activeVideoMinFrameDuration.isValid
    let maxValid = dev.activeVideoMaxFrameDuration.isValid
    let minFps: Any = minValid && dev.activeVideoMinFrameDuration.seconds > 0
        ? (1.0 / dev.activeVideoMinFrameDuration.seconds) : NSNull()
    let maxFps: Any = maxValid && dev.activeVideoMaxFrameDuration.seconds > 0
        ? (1.0 / dev.activeVideoMaxFrameDuration.seconds) : NSNull()
    let payload: [String: Any] = [
        "center_stage_mode": modeName,
        "center_stage_enabled": AVCaptureDevice.isCenterStageEnabled,
        "illegal_center_stage_write": AVCaptureDevice.illegalCenterStageWrite,
        "auto_vfr_supported": dev.activeFormat.isAutoVideoFrameRateSupported,
        "auto_vfr_enabled": dev.isAutoVideoFrameRateEnabled,
        "min_dur_valid": minValid,
        "max_dur_valid": maxValid,
        "min_dur_fps": minFps,
        "max_dur_fps": maxFps,
        "video_effects_prompt_count": AVCaptureDevice.videoEffectsPromptCount,
    ]
    guard let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]),
          data.count <= capacity else { return 0 }
    data.copyBytes(to: buffer, count: data.count)
    return data.count
}
