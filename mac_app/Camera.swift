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
    let queue = DispatchQueue(label: "MirrXor.video")
    let lock = NSLock()
    let ispLock = NSLock()
    let ispGuard = CameraISPGuard()
    var frame: CVPixelBuffer?
    var stamp = 0.0
    var presentationTime: Double?
    var wallOffset: Double?
    var discontinuity = false
    var interrupted = false
    var disconnected = false
    var active = false
    var generation: UInt64 = 0
    var activeOutput: AVCaptureVideoDataOutput?
    var observers: [NSObjectProtocol] = []
    var device: AVCaptureDevice?
    var ispStatusJSON: Data?

    func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer,
                       from connection: AVCaptureConnection) {
        lock.lock()
        defer { lock.unlock() }
        guard active, activeOutput === output, !interrupted, !disconnected, !discontinuity else {
            return
        }
        let uptime = ProcessInfo.processInfo.systemUptime
        let currentWallOffset = Date().timeIntervalSince1970 - uptime
        if let initialOffset = wallOffset, abs(currentWallOffset - initialOffset) > 1.0 {
            discontinuity = true
            active = false
            frame = nil
            return
        }
        let pts = CMSampleBufferGetPresentationTimeStamp(sample).seconds
        if let previous = presentationTime, pts <= previous || pts - previous > 0.55 {
            discontinuity = true
        }
        if !pts.isFinite { discontinuity = true }
        if discontinuity {
            active = false
            frame = nil
            return
        }
        presentationTime = pts
        frame = CMSampleBufferGetImageBuffer(sample)
        stamp = uptime
    }

    func teardown() {
        lock.lock()
        generation &+= 1
        active = false
        activeOutput = nil
        frame = nil
        stamp = 0.0
        presentationTime = nil
        wallOffset = nil
        discontinuity = false
        interrupted = false
        disconnected = false
        device = nil
        ispStatusJSON = nil
        let existingObservers = observers
        observers.removeAll()
        lock.unlock()

        for observer in existingObservers {
            NotificationCenter.default.removeObserver(observer)
        }
        ispLock.lock()
        ispGuard.restoreOnTeardown()
        ispLock.unlock()
        if session.isRunning {
            session.stopRunning()
        }
        session.beginConfiguration()
        for input in session.inputs {
            session.removeInput(input)
        }
        for output in session.outputs {
            session.removeOutput(output)
        }
        session.commitConfiguration()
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
        teardown()
        guard selected.isConnected, !selected.isSuspended else { return -1 }
        guard let input = try? AVCaptureDeviceInput(device: selected) else { return -1 }
        let output = AVCaptureVideoDataOutput()
        output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
        output.alwaysDiscardsLateVideoFrames = true
        output.setSampleBufferDelegate(self, queue: queue)

        session.beginConfiguration()
        guard session.canAddInput(input) else {
            session.commitConfiguration()
            return -1
        }
        session.addInput(input)
        for preset in [AVCaptureSession.Preset.vga640x480, .hd1280x720, .medium] {
            if session.canSetSessionPreset(preset) {
                session.sessionPreset = preset
                break
            }
        }
        guard session.canAddOutput(output) else {
            session.removeInput(input)
            session.commitConfiguration()
            return -1
        }
        session.addOutput(output)
        session.commitConfiguration()

        ispLock.lock()
        let ispEvent = ispGuard.applySessionGuards(avDevice: selected, avInput: input)
        let initialISPData = try? ispEvent.toJSONData(prettyPrinted: false)
        ispLock.unlock()

        let uptime = ProcessInfo.processInfo.systemUptime
        lock.lock()
        generation &+= 1
        let sessionGen = generation
        device = selected
        activeOutput = output
        ispStatusJSON = initialISPData
        wallOffset = Date().timeIntervalSince1970 - uptime
        active = true
        lock.unlock()

        let center = NotificationCenter.default
        let onInterrupt = { [weak self] (_: Notification) in
            guard let self else { return }
            self.lock.lock()
            let match = self.generation == sessionGen
            if match {
                self.interrupted = true
                self.active = false
                self.frame = nil
            }
            self.lock.unlock()
            if match {
                self.session.stopRunning()
            }
        }
        let onDisconnect = { [weak self] (_: Notification) in
            guard let self else { return }
            self.lock.lock()
            let match = self.generation == sessionGen
            if match {
                self.disconnected = true
                self.active = false
                self.frame = nil
            }
            self.lock.unlock()
            if match {
                self.session.stopRunning()
            }
        }
        let registered = [
            center.addObserver(forName: AVCaptureSession.wasInterruptedNotification,
                               object: session, queue: nil, using: onInterrupt),
            center.addObserver(forName: AVCaptureSession.runtimeErrorNotification,
                               object: session, queue: nil, using: onInterrupt),
            center.addObserver(forName: AVCaptureDevice.wasDisconnectedNotification,
                               object: selected, queue: nil, using: onDisconnect),
        ]
        lock.lock()
        observers = registered
        lock.unlock()

        session.startRunning()
        if !session.isRunning {
            teardown()
            return -1
        }
        return 1
    }

    func readISPStatusJSON(_ buffer: UnsafeMutablePointer<UInt8>, _ capacity: Int) -> Int {
        lock.lock()
        let isActive = active
        let currentDevice = device
        let cached = ispStatusJSON
        lock.unlock()

        guard isActive else { return 0 }
        let data: Data?
        if let currentDevice {
            ispLock.lock()
            let event = ispGuard.evaluateStatus(avDevice: currentDevice)
            let fresh = try? event.toJSONData(prettyPrinted: false)
            ispLock.unlock()
            if let fresh {
                lock.lock()
                if active, device === currentDevice {
                    ispStatusJSON = fresh
                }
                lock.unlock()
            }
            data = fresh ?? cached
        } else {
            data = cached
        }
        guard let data, data.count <= capacity else { return 0 }
        data.copyBytes(to: buffer, count: data.count)
        return data.count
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
    // Ask AVFoundation before taking the lock. Its notifications need the lock as well.
    let suspended = camera.device?.isSuspended == true
    let available = camera.device?.isConnected == true && camera.session.isRunning
    camera.lock.lock()
    // Read the clock after taking the lock. A frame can arrive while this waits, and next to an
    // earlier reading it would seem to come from the future, which counts as a time jump.
    let uptime = ProcessInfo.processInfo.systemUptime
    let currentWallOffset = Date().timeIntervalSince1970 - uptime
    if camera.disconnected {
        camera.lock.unlock()
        return -1
    }
    if camera.interrupted {
        camera.lock.unlock()
        return -3
    }
    if camera.discontinuity {
        camera.lock.unlock()
        return -2
    }
    if let initialOffset = camera.wallOffset, abs(currentWallOffset - initialOffset) > 1.0 {
        camera.discontinuity = true
        camera.active = false
        camera.frame = nil
        camera.lock.unlock()
        camera.session.stopRunning()
        return -2
    }
    if suspended {
        camera.interrupted = true
        camera.active = false
        camera.frame = nil
        camera.lock.unlock()
        camera.session.stopRunning()
        return -3
    }
    guard camera.active, available else {
        camera.lock.unlock()
        return -1
    }
    let pixel = camera.frame
    camera.frame = nil
    let age = uptime - camera.stamp
    if pixel != nil && (!age.isFinite || age < 0 || age > 0.55) {
        camera.discontinuity = true
        camera.active = false
        camera.lock.unlock()
        camera.session.stopRunning()
        return -2
    }
    info[2] = age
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

@_cdecl("pulse_isp_status")
public func ispStatus(_ buffer: UnsafeMutablePointer<UInt8>, _ capacity: Int) -> Int {
    camera.readISPStatusJSON(buffer, capacity)
}

@_cdecl("pulse_close")
public func stop() {
    camera.teardown()
}
