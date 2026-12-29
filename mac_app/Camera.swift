import AVFoundation
import Foundation

private func devices() -> [AVCaptureDevice] {
    AVCaptureDevice.DiscoverySession(
        deviceTypes: [.builtInWideAngleCamera, .external, .continuityCamera],
        mediaType: .video, position: .unspecified).devices
}

private func authStatusCode(_ status: AVAuthorizationStatus) -> Int32 {
    switch status {
    case .notDetermined:
        return 0
    case .authorized:
        return 1
    case .denied:
        return -2
    case .restricted:
        return -3
    @unknown default:
        return -5
    }
}

private func openFailureCode(_ status: AVAuthorizationStatus) -> Int32 {
    switch status {
    case .authorized:
        return 1
    case .denied:
        return -2
    case .restricted:
        return -3
    case .notDetermined:
        return -4
    @unknown default:
        return -5
    }
}

@_cdecl("pulse_devices")
public func list(_ buffer: UnsafeMutablePointer<UInt8>, _ capacity: Int) -> Int {
    let items = devices().map { [$0.uniqueID, $0.localizedName] }
    guard let data = try? JSONEncoder().encode(items), data.count <= capacity else { return 0 }
    data.copyBytes(to: buffer, count: data.count)
    return data.count
}

// Non-prompting read of AVAuthorizationStatus for video capture only.
@_cdecl("pulse_auth_status")
public func authStatus() -> Int32 {
    authStatusCode(AVCaptureDevice.authorizationStatus(for: .video))
}

// A single latest frame. Never create an audio input or a file output.
private final class Camera: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    let session = AVCaptureSession()
    let queue = DispatchQueue(label: "Pulse.video")
    let lock = NSLock()
    var frame: CVPixelBuffer?
    var stamp = 0.0
    var presentationTime: Double?
    var discontinuity = false
    var device: AVCaptureDevice?

    func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer,
                       from connection: AVCaptureConnection) {
        lock.lock()
        defer { lock.unlock() }
        let pts = CMSampleBufferGetPresentationTimeStamp(sample).seconds
        if let previous = presentationTime, pts <= previous || pts - previous > 0.55 {
            discontinuity = true
        }
        if !pts.isFinite { discontinuity = true }
        presentationTime = pts
        frame = CMSampleBufferGetImageBuffer(sample)
        stamp = ProcessInfo.processInfo.systemUptime
    }

    func start(_ id: String) -> Int32 {
        let initial = AVCaptureDevice.authorizationStatus(for: .video)
        switch initial {
        case .denied, .restricted:
            return openFailureCode(initial)
        case .notDetermined:
            guard let selected = devices().first(where: { $0.uniqueID == id }) else { return -1 }
            let done = DispatchSemaphore(value: 0)
            AVCaptureDevice.requestAccess(for: .video) { _ in done.signal() }
            done.wait()
            let updated = AVCaptureDevice.authorizationStatus(for: .video)
            guard updated == .authorized else { return openFailureCode(updated) }
            return beginSession(selected)
        case .authorized:
            guard let selected = devices().first(where: { $0.uniqueID == id }) else { return -1 }
            return beginSession(selected)
        @unknown default:
            return -5
        }
    }

    private func beginSession(_ selected: AVCaptureDevice) -> Int32 {
        guard let input = try? AVCaptureDeviceInput(device: selected),
              session.canAddInput(input) else { return -1 }
        device = selected
        session.addInput(input)
        for preset in [AVCaptureSession.Preset.vga640x480, .hd1280x720, .medium] {
            if session.canSetSessionPreset(preset) {
                session.sessionPreset = preset
                break
            }
        }
        let output = AVCaptureVideoDataOutput()
        output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
        output.alwaysDiscardsLateVideoFrames = true
        output.setSampleBufferDelegate(self, queue: queue)
        guard session.canAddOutput(output) else { return -1 }
        session.addOutput(output)
        session.startRunning()
        return session.isRunning ? 1 : -1
    }
}

private let camera = Camera()

@_cdecl("pulse_open")
public func start(_ id: UnsafePointer<CChar>) -> Int32 {
    camera.start(String(cString: id))
}

@_cdecl("pulse_read")
public func readFrame(_ dst: UnsafeMutableRawPointer, _ capacity: Int,
                      _ info: UnsafeMutablePointer<Double>) -> Int32 {
    RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.002))
    guard camera.device?.isConnected == true, camera.session.isRunning else { return -1 }
    camera.lock.lock()
    if camera.discontinuity {
        camera.lock.unlock()
        return -2
    }
    let pixel = camera.frame
    camera.frame = nil
    info[2] = ProcessInfo.processInfo.systemUptime - camera.stamp
    camera.lock.unlock()
    guard let pixel else { return 0 }
    let w = CVPixelBufferGetWidth(pixel), h = CVPixelBufferGetHeight(pixel)
    guard w*h*4 <= capacity, CVPixelBufferLockBaseAddress(pixel, .readOnly) == kCVReturnSuccess
        else { return -1 }
    defer { CVPixelBufferUnlockBaseAddress(pixel, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddress(pixel) else { return -1 }
    let stride = CVPixelBufferGetBytesPerRow(pixel)
    for i in 0..<h {
        memcpy(dst.advanced(by: i*w*4), base.advanced(by: i*stride), w*4)
    }
    info[0] = Double(w)
    info[1] = Double(h)
    return 1
}

@_cdecl("pulse_close")
public func stop() {
    camera.session.stopRunning()
    camera.lock.lock()
    camera.frame = nil
    camera.lock.unlock()
}
