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

final class AVCaptureDevice: NSObject {
    enum DeviceType { case builtInWideAngleCamera, external, continuityCamera }
    enum Position { case unspecified }
    struct DiscoverySession {
        init(deviceTypes: [DeviceType], mediaType: AVMediaType, position: Position) {}
        var devices: [AVCaptureDevice] { all.filter(\.isConnected) }
    }
    static let wasDisconnectedNotification = Notification.Name("fake.disconnected")
    static let all = [AVCaptureDevice("cam-1"), AVCaptureDevice("cam-2")]
    static func authorizationStatus(for: AVMediaType) -> AVAuthorizationStatus { .authorized }
    static func requestAccess(for: AVMediaType, completionHandler: @escaping (Bool) -> Void) {
        completionHandler(true)
    }
    let uniqueID: String
    var localizedName: String { "Synthetic " + uniqueID }
    var isConnected = true, isSuspended = false
    init(_ id: String) { uniqueID = id }
}

final class AVCaptureDeviceInput {
    init(device: AVCaptureDevice) throws {}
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
