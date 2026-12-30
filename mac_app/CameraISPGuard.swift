import AVFoundation
import CoreMedia
import Foundation

// MARK: - Schema & Core Value Types

public enum CameraDeviceClass: String, Codable, Sendable, Equatable {
    case builtIn = "built_in"
    case continuity = "continuity"
    case externalUVC = "external_uvc"
    case unknown = "unknown"
}

public enum ISPGuardSeverity: String, Codable, Sendable, Equatable {
    case ok = "ok"
    case advisory = "advisory"
    case warning = "warning"
    case degraded = "degraded"
}

public enum CFRLockStrategy: String, Codable, Sendable, Equatable {
    case lockedInputFrameDuration = "locked_input_frame_duration"
    case minMaxFrameDuration = "min_max_frame_duration"
    case fallbackSupportedFPS = "fallback_supported_fps"
    case unsupported = "unsupported"
    case lockFailed = "lock_failed"
    case disabled = "disabled"
}

public enum CenterStageModeValue: String, Codable, Sendable, Equatable {
    case user = "user"
    case app = "app"
    case cooperative = "cooperative"

    public init(avMode: AVCaptureDevice.CenterStageControlMode) {
        switch avMode {
        case .user:
            self = .user
        case .app:
            self = .app
        case .cooperative:
            self = .cooperative
        @unknown default:
            self = .user
        }
    }

    public var avMode: AVCaptureDevice.CenterStageControlMode {
        switch self {
        case .user:
            return .user
        case .app:
            return .app
        case .cooperative:
            return .cooperative
        }
    }
}

public struct FrameRateRangeSpec: Codable, Sendable, Equatable {
    public let minFrameRate: Double
    public let maxFrameRate: Double

    public init(minFrameRate: Double, maxFrameRate: Double) {
        self.minFrameRate = minFrameRate
        self.maxFrameRate = maxFrameRate
    }

    public func supports(fps: Double, epsilon: Double = 1e-3) -> Bool {
        guard fps.isFinite, fps > 0 else { return false }
        return fps + epsilon >= minFrameRate && fps - epsilon <= maxFrameRate
    }
}

public struct ISPGuardConfig: Codable, Sendable, Equatable {
    public let targetFPS: Double
    public let disableCenterStage: Bool
    public let restoreOnTeardown: Bool
    public let allowFallbackCFR: Bool
    public let attemptBestEffortAVFoundationLock: Bool
    public let mainsFrequencyHz: Int
    public let settleWarmupMs: Int

    public init(
        targetFPS: Double = 30.0,
        disableCenterStage: Bool = true,
        restoreOnTeardown: Bool = true,
        allowFallbackCFR: Bool = true,
        attemptBestEffortAVFoundationLock: Bool = false,
        mainsFrequencyHz: Int = 60,
        settleWarmupMs: Int = 1500
    ) {
        self.targetFPS = targetFPS
        self.disableCenterStage = disableCenterStage
        self.restoreOnTeardown = restoreOnTeardown
        self.allowFallbackCFR = allowFallbackCFR
        self.attemptBestEffortAVFoundationLock = attemptBestEffortAVFoundationLock
        self.mainsFrequencyHz = mainsFrequencyHz == 50 ? 50 : 60
        self.settleWarmupMs = max(0, settleWarmupMs)
    }
}

public struct VideoEffectsSnapshot: Codable, Sendable, Equatable {
    public let centerStageControlMode: CenterStageModeValue
    public let centerStageEnabled: Bool
    public let centerStageActive: Bool
    public let centerStageDisabledProgrammatically: Bool
    public let studioLightEnabled: Bool
    public let studioLightActive: Bool
    public let portraitEffectEnabled: Bool
    public let portraitEffectActive: Bool
    public let backgroundReplacementEnabled: Bool
    public let backgroundReplacementActive: Bool
    public let reactionEffectsEnabled: Bool
    public let reactionEffectGesturesEnabled: Bool
    public let reactionEffectsInProgressCount: Int

    enum CodingKeys: String, CodingKey {
        case centerStageControlMode = "center_stage_control_mode"
        case centerStageEnabled = "center_stage_enabled"
        case centerStageActive = "center_stage_active"
        case centerStageDisabledProgrammatically = "center_stage_disabled_programmatically"
        case studioLightEnabled = "studio_light_enabled"
        case studioLightActive = "studio_light_active"
        case portraitEffectEnabled = "portrait_effect_enabled"
        case portraitEffectActive = "portrait_effect_active"
        case backgroundReplacementEnabled = "background_replacement_enabled"
        case backgroundReplacementActive = "background_replacement_active"
        case reactionEffectsEnabled = "reaction_effects_enabled"
        case reactionEffectGesturesEnabled = "reaction_effect_gestures_enabled"
        case reactionEffectsInProgressCount = "reaction_effects_in_progress_count"
    }
}

public struct CFRLockResult: Codable, Sendable, Equatable {
    public let requestedFPS: Double
    public let appliedFPS: Double?
    public let strategy: CFRLockStrategy
    public let autoVideoFrameRateCleared: Bool
    public let isLocked: Bool
    public let reason: String

    enum CodingKeys: String, CodingKey {
        case requestedFPS = "requested_fps"
        case appliedFPS = "applied_fps"
        case strategy
        case autoVideoFrameRateCleared = "auto_video_frame_rate_cleared"
        case isLocked = "is_locked"
        case reason
    }
}

public struct UVCLockStep: Codable, Sendable, Equatable {
    public let order: Int
    public let control: String
    public let action: String
    public let valueHint: String

    enum CodingKeys: String, CodingKey {
        case order
        case control
        case action
        case valueHint = "value_hint"
    }
}

public struct UVCCapabilityContract: Codable, Sendable, Equatable {
    public let deviceClass: CameraDeviceClass
    public let modelID: String
    public let vendorIDHex: String?
    public let productIDHex: String?
    public let knownProfileName: String?
    public let uvcControlEligible: Bool
    public let hardwareAWBLockGuaranteed: Bool
    public let downstreamAWBStepGuardRequired: Bool
    public let requiresNonExclusiveIOKitControl: Bool
    public let appSandboxCompatible: Bool
    public let restoreAutoOnClose: Bool
    public let settleWarmupMs: Int
    public let mainsFrequencyHz: Int
    public let lockSequence: [UVCLockStep]
    public let reason: String

    enum CodingKeys: String, CodingKey {
        case deviceClass = "device_class"
        case modelID = "model_id"
        case vendorIDHex = "vendor_id_hex"
        case productIDHex = "product_id_hex"
        case knownProfileName = "known_profile_name"
        case uvcControlEligible = "uvc_control_eligible"
        case hardwareAWBLockGuaranteed = "hardware_awb_lock_guaranteed"
        case downstreamAWBStepGuardRequired = "downstream_awb_step_guard_required"
        case requiresNonExclusiveIOKitControl = "requires_non_exclusive_iokit_control"
        case appSandboxCompatible = "app_sandbox_compatible"
        case restoreAutoOnClose = "restore_auto_on_close"
        case settleWarmupMs = "settle_warmup_ms"
        case mainsFrequencyHz = "mains_frequency_hz"
        case lockSequence = "lock_sequence"
        case reason
    }
}

public struct AVFoundationLockSnapshot: Codable, Sendable, Equatable {
    public let wbLockSupported: Bool
    public let wbLockApplied: Bool
    public let aeLockSupported: Bool
    public let aeLockApplied: Bool
    public let isAdjustingWhiteBalance: Bool
    public let isAdjustingExposure: Bool
    public let deferredUntilSettled: Bool
    public let downstreamAWBStepGuardRequired: Bool

    enum CodingKeys: String, CodingKey {
        case wbLockSupported = "wb_lock_supported"
        case wbLockApplied = "wb_lock_applied"
        case aeLockSupported = "ae_lock_supported"
        case aeLockApplied = "ae_lock_applied"
        case isAdjustingWhiteBalance = "is_adjusting_white_balance"
        case isAdjustingExposure = "is_adjusting_exposure"
        case deferredUntilSettled = "deferred_until_settled"
        case downstreamAWBStepGuardRequired = "downstream_awb_step_guard_required"
    }
}

public struct ISPGuardStatusEvent: Codable, Sendable, Equatable {
    public let schemaVersion: String
    public let deviceID: String
    public let deviceName: String
    public let deviceClass: CameraDeviceClass
    public let severity: ISPGuardSeverity
    public let activeDistortingEffects: [String]
    public let shouldPromptVideoEffectsUI: Bool
    public let systemUIAction: String?
    public let userGuidance: String
    public let infoPlistHint: String?
    public let effects: VideoEffectsSnapshot
    public let cfr: CFRLockResult
    public let uvcContract: UVCCapabilityContract
    public let avfoundationLock: AVFoundationLockSnapshot

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case deviceID = "device_id"
        case deviceName = "device_name"
        case deviceClass = "device_class"
        case severity
        case activeDistortingEffects = "active_distorting_effects"
        case shouldPromptVideoEffectsUI = "should_prompt_video_effects_ui"
        case systemUIAction = "system_ui_action"
        case userGuidance = "user_guidance"
        case infoPlistHint = "info_plist_hint"
        case effects
        case cfr
        case uvcContract = "uvc_contract"
        case avfoundationLock = "avfoundation_lock"
    }

    public func toJSONData(prettyPrinted: Bool = false) throws -> Data {
        let encoder = JSONEncoder()
        var formatting: JSONEncoder.OutputFormatting = [.sortedKeys]
        if prettyPrinted {
            formatting.insert(.prettyPrinted)
        }
        encoder.outputFormatting = formatting
        return try encoder.encode(self)
    }
}

// MARK: - Protocol Abstractions (Zero Physical Camera Access in Tests)

public protocol SystemVideoEffectsControlling: AnyObject {
    var centerStageControlMode: CenterStageModeValue { get set }
    var isCenterStageEnabled: Bool { get set }
    var isStudioLightEnabled: Bool { get }
    var isPortraitEffectEnabled: Bool { get }
    var isBackgroundReplacementEnabled: Bool { get }
    var reactionEffectsEnabled: Bool { get }
    var reactionEffectGesturesEnabled: Bool { get }
    func showVideoEffectsUI()
}

public protocol CameraISPInputControlling: AnyObject {
    var isLockedVideoFrameDurationSupported: Bool { get }
    var activeLockedVideoFrameDuration: CMTime { get set }
}

public protocol CameraISPDeviceControlling: AnyObject {
    var uniqueID: String { get }
    var localizedName: String { get }
    var modelID: String { get }
    var deviceClass: CameraDeviceClass { get }

    var isCenterStageActive: Bool { get }
    var isStudioLightActive: Bool { get }
    var isPortraitEffectActive: Bool { get }
    var isBackgroundReplacementActive: Bool { get }
    var reactionEffectsInProgressCount: Int { get }

    var supportedFrameRateRanges: [FrameRateRangeSpec] { get }
    var isAutoVideoFrameRateSupported: Bool { get }
    var isAutoVideoFrameRateEnabled: Bool { get set }
    var activeVideoMinFrameDuration: CMTime { get set }
    var activeVideoMaxFrameDuration: CMTime { get set }
    var minSupportedLockedVideoFrameDuration: CMTime { get }
    func listedFrameDuration(closestTo duration: CMTime) -> CMTime

    var isWhiteBalanceLockedSupported: Bool { get }
    var isWhiteBalanceLocked: Bool { get }
    var isAdjustingWhiteBalance: Bool { get }
    var isExposureLockedSupported: Bool { get }
    var isExposureLocked: Bool { get }
    var isAdjustingExposure: Bool { get }

    func lockForConfiguration() throws
    func unlockForConfiguration()
    func setWhiteBalanceLocked() -> Bool
    func setExposureLocked() -> Bool
}

// MARK: - Production macOS AVFoundation Adapters

public final class SystemAVFoundationVideoEffectsController: SystemVideoEffectsControlling {
    public init() {}

    public var centerStageControlMode: CenterStageModeValue {
        get { CenterStageModeValue(avMode: AVCaptureDevice.centerStageControlMode) }
        set { AVCaptureDevice.centerStageControlMode = newValue.avMode }
    }

    public var isCenterStageEnabled: Bool {
        get { AVCaptureDevice.isCenterStageEnabled }
        set { AVCaptureDevice.isCenterStageEnabled = newValue }
    }

    public var isStudioLightEnabled: Bool {
        AVCaptureDevice.isStudioLightEnabled
    }

    public var isPortraitEffectEnabled: Bool {
        AVCaptureDevice.isPortraitEffectEnabled
    }

    public var isBackgroundReplacementEnabled: Bool {
        AVCaptureDevice.isBackgroundReplacementEnabled
    }

    public var reactionEffectsEnabled: Bool {
        AVCaptureDevice.reactionEffectsEnabled
    }

    public var reactionEffectGesturesEnabled: Bool {
        AVCaptureDevice.reactionEffectGesturesEnabled
    }

    public func showVideoEffectsUI() {
        AVCaptureDevice.showSystemUserInterface(.videoEffects)
    }
}

public final class AVFoundationDeviceInputAdapter: CameraISPInputControlling {
    public let input: AVCaptureDeviceInput

    public init(_ input: AVCaptureDeviceInput) {
        self.input = input
    }

    public var isLockedVideoFrameDurationSupported: Bool {
        if #available(macOS 26.0, *) {
            return input.isLockedVideoFrameDurationSupported
        }
        return false
    }

    public var activeLockedVideoFrameDuration: CMTime {
        get {
            if #available(macOS 26.0, *) {
                return input.activeLockedVideoFrameDuration
            }
            return .invalid
        }
        set {
            if #available(macOS 26.0, *) {
                input.activeLockedVideoFrameDuration = newValue
            }
        }
    }
}

public final class AVFoundationDeviceAdapter: CameraISPDeviceControlling {
    public let device: AVCaptureDevice

    public init(_ device: AVCaptureDevice) {
        self.device = device
    }

    public var uniqueID: String { device.uniqueID }
    public var localizedName: String { device.localizedName }
    public var modelID: String { device.modelID }

    public var deviceClass: CameraDeviceClass {
        if device.isContinuityCamera || device.deviceType == .continuityCamera {
            return .continuity
        }
        if device.deviceType == .external {
            return .externalUVC
        }
        if device.deviceType == .builtInWideAngleCamera {
            return .builtIn
        }
        return .unknown
    }

    public var isCenterStageActive: Bool { device.isCenterStageActive }
    public var isStudioLightActive: Bool { device.isStudioLightActive }
    public var isPortraitEffectActive: Bool { device.isPortraitEffectActive }
    public var isBackgroundReplacementActive: Bool { device.isBackgroundReplacementActive }
    public var reactionEffectsInProgressCount: Int { device.reactionEffectsInProgress.count }

    public var supportedFrameRateRanges: [FrameRateRangeSpec] {
        device.activeFormat.videoSupportedFrameRateRanges.map {
            FrameRateRangeSpec(minFrameRate: $0.minFrameRate, maxFrameRate: $0.maxFrameRate)
        }
    }

    public var isAutoVideoFrameRateSupported: Bool {
        device.activeFormat.isAutoVideoFrameRateSupported
    }

    public var isAutoVideoFrameRateEnabled: Bool {
        get { device.isAutoVideoFrameRateEnabled }
        set { device.isAutoVideoFrameRateEnabled = newValue }
    }

    public var activeVideoMinFrameDuration: CMTime {
        get { device.activeVideoMinFrameDuration }
        set { device.activeVideoMinFrameDuration = newValue }
    }

    public var activeVideoMaxFrameDuration: CMTime {
        get { device.activeVideoMaxFrameDuration }
        set { device.activeVideoMaxFrameDuration = newValue }
    }

    public var minSupportedLockedVideoFrameDuration: CMTime {
        if #available(macOS 26.0, *) {
            return device.minSupportedLockedVideoFrameDuration
        }
        return .invalid
    }

    /// Nearest frame duration listed by the active format's supported ranges.
    /// AVFoundation raises NSInvalidArgumentException for any duration outside them.
    public func listedFrameDuration(closestTo duration: CMTime) -> CMTime {
        device.activeFormat.videoSupportedFrameRateRanges
            .map { min(max(duration, $0.minFrameDuration), $0.maxFrameDuration) }
            .min { abs(($0 - duration).seconds) < abs(($1 - duration).seconds) } ?? duration
    }

    public var isWhiteBalanceLockedSupported: Bool {
        device.isWhiteBalanceModeSupported(.locked)
    }

    public var isWhiteBalanceLocked: Bool {
        device.whiteBalanceMode == .locked
    }

    public var isAdjustingWhiteBalance: Bool {
        device.isAdjustingWhiteBalance
    }

    public var isExposureLockedSupported: Bool {
        device.isExposureModeSupported(.locked)
    }

    public var isExposureLocked: Bool {
        device.exposureMode == .locked
    }

    public var isAdjustingExposure: Bool {
        device.isAdjustingExposure
    }

    public func lockForConfiguration() throws {
        try device.lockForConfiguration()
    }

    public func unlockForConfiguration() {
        device.unlockForConfiguration()
    }

    public func setWhiteBalanceLocked() -> Bool {
        guard device.isWhiteBalanceModeSupported(.locked) else { return false }
        device.whiteBalanceMode = .locked
        return device.whiteBalanceMode == .locked
    }

    public func setExposureLocked() -> Bool {
        guard device.isExposureModeSupported(.locked) else { return false }
        device.exposureMode = .locked
        return device.exposureMode == .locked
    }
}

// MARK: - USB UVC Capability Registry & Contract Builder

public enum UVCProfileRegistry {
    private struct KnownCamera {
        let vendorID: UInt16
        let productID: UInt16
        let name: String
    }

    private static let knownCameras: [KnownCamera] = [
        KnownCamera(vendorID: 0x046D, productID: 0x085E, name: "Logitech Brio"),
        KnownCamera(vendorID: 0x046D, productID: 0x082D, name: "Logitech C920"),
        KnownCamera(vendorID: 0x046D, productID: 0x085C, name: "Logitech C922 Pro Stream"),
        KnownCamera(vendorID: 0x046D, productID: 0x0893, name: "Logitech StreamCam"),
        KnownCamera(vendorID: 0x0FD9, productID: 0x0078, name: "Elgato Facecam"),
    ]

    /// Parses decimal or hex VID/PID tokens from macOS AVFoundation modelID strings,
    /// e.g. "UVC Camera VendorID_1133 ProductID_2142" or "VendorID_0x046d ProductID_0x085e".
    public static func parseVendorProductID(from modelID: String) -> (vendorID: UInt16, productID: UInt16)? {
        guard
            let vendor = extractID(prefix: "VendorID_", in: modelID),
            let product = extractID(prefix: "ProductID_", in: modelID)
        else {
            return nil
        }
        return (vendor, product)
    }

    private static func extractID(prefix: String, in text: String) -> UInt16? {
        guard let range = text.range(of: prefix, options: [.caseInsensitive]) else {
            return nil
        }
        let tail = text[range.upperBound...]
        let token = tail.prefix { ch in
            ch.isNumber || ch == "x" || ch == "X" || ("a"..."f").contains(ch.lowercased())
        }
        guard !token.isEmpty else { return nil }
        let s = String(token)
        if s.lowercased().hasPrefix("0x") {
            return UInt16(s.dropFirst(2), radix: 16)
        }
        return UInt16(s, radix: 10)
    }

    public static func hexID(_ value: UInt16) -> String {
        String(format: "0x%04x", value)
    }

    public static func buildContract(
        deviceClass: CameraDeviceClass,
        modelID: String,
        config: ISPGuardConfig
    ) -> UVCCapabilityContract {
        let parsed = parseVendorProductID(from: modelID)
        let vendorHex = parsed.map { hexID($0.vendorID) }
        let productHex = parsed.map { hexID($0.productID) }
        let knownName = parsed.flatMap { ids in
            knownCameras.first(where: { $0.vendorID == ids.vendorID && $0.productID == ids.productID })?.name
        }

        switch deviceClass {
        case .builtIn:
            return UVCCapabilityContract(
                deviceClass: .builtIn,
                modelID: modelID,
                vendorIDHex: nil,
                productIDHex: nil,
                knownProfileName: nil,
                uvcControlEligible: false,
                hardwareAWBLockGuaranteed: false,
                downstreamAWBStepGuardRequired: true,
                requiresNonExclusiveIOKitControl: false,
                appSandboxCompatible: true,
                restoreAutoOnClose: false,
                settleWarmupMs: config.settleWarmupMs,
                mainsFrequencyHz: config.mainsFrequencyHz,
                lockSequence: [],
                reason: "Built-in Apple Silicon MacBook cameras use an internal MIPI/ISP driver (non-UVC); macOS does not guarantee hardware AWB/AE lock."
            )

        case .continuity:
            return UVCCapabilityContract(
                deviceClass: .continuity,
                modelID: modelID,
                vendorIDHex: nil,
                productIDHex: nil,
                knownProfileName: nil,
                uvcControlEligible: false,
                hardwareAWBLockGuaranteed: false,
                downstreamAWBStepGuardRequired: true,
                requiresNonExclusiveIOKitControl: false,
                appSandboxCompatible: true,
                restoreAutoOnClose: false,
                settleWarmupMs: config.settleWarmupMs,
                mainsFrequencyHz: config.mainsFrequencyHz,
                lockSequence: [],
                reason: "iPhone Continuity Camera streams over CMIO under MacOSX.sdk; direct USB UVC and iOS manual ISP locks are unavailable."
            )

        case .externalUVC:
            let powerLineCode = config.mainsFrequencyHz == 50 ? "1 (50 Hz)" : "2 (60 Hz)"
            let sequence: [UVCLockStep] = [
                UVCLockStep(order: 1, control: "warmup_settle", action: "wait_and_read", valueHint: "wait \(config.settleWarmupMs)ms then read exposure-time-abs, gain, white-balance-temp"),
                UVCLockStep(order: 2, control: "auto-exposure-priority", action: "write", valueHint: "0 (prevent low-light FPS drop)"),
                UVCLockStep(order: 3, control: "auto-exposure-mode", action: "write", valueHint: "1 (UVC Manual Mode)"),
                UVCLockStep(order: 4, control: "exposure-time-abs+gain", action: "write", valueHint: "settled exposure-time-abs and gain"),
                UVCLockStep(order: 5, control: "auto-white-balance-temp", action: "write", valueHint: "0 (disable auto white balance)"),
                UVCLockStep(order: 6, control: "white-balance-temp", action: "write", valueHint: "settled Kelvin temperature"),
                UVCLockStep(order: 7, control: "power-line-freq", action: "write", valueHint: powerLineCode),
            ]
            let label = knownName ?? "Generic External USB UVC Camera"
            return UVCCapabilityContract(
                deviceClass: .externalUVC,
                modelID: modelID,
                vendorIDHex: vendorHex,
                productIDHex: productHex,
                knownProfileName: knownName,
                uvcControlEligible: true,
                hardwareAWBLockGuaranteed: false,
                downstreamAWBStepGuardRequired: true,
                requiresNonExclusiveIOKitControl: true,
                appSandboxCompatible: false,
                restoreAutoOnClose: true,
                settleWarmupMs: config.settleWarmupMs,
                mainsFrequencyHz: config.mainsFrequencyHz,
                lockSequence: sequence,
                reason: "\(label) is eligible for non-exclusive IOKit UVC AWB/AE locking after \(config.settleWarmupMs)ms settle; verify readback and keep downstream AWB step guard active."
            )

        case .unknown:
            return UVCCapabilityContract(
                deviceClass: .unknown,
                modelID: modelID,
                vendorIDHex: vendorHex,
                productIDHex: productHex,
                knownProfileName: nil,
                uvcControlEligible: false,
                hardwareAWBLockGuaranteed: false,
                downstreamAWBStepGuardRequired: true,
                requiresNonExclusiveIOKitControl: false,
                appSandboxCompatible: true,
                restoreAutoOnClose: false,
                settleWarmupMs: config.settleWarmupMs,
                mainsFrequencyHz: config.mainsFrequencyHz,
                lockSequence: [],
                reason: "Unclassified camera device; refusing to assume hardware AWB/AE lock support."
            )
        }
    }
}

// MARK: - CameraISPGuard Coordinator

public final class CameraISPGuard {
    public static let schemaVersion = "1.0"
    public static let videoEffectsUIAction = "showSystemUserInterface(.videoEffects)"
    public static let reactionsInfoPlistHint = "NSCameraReactionEffectGesturesEnabledDefault = false"

    private let config: ISPGuardConfig
    private let systemEffects: SystemVideoEffectsControlling

    private var savedCenterStageState: (mode: CenterStageModeValue, enabled: Bool)?
    private var centerStageDisabledByGuard = false
    private weak var guardedDevice: CameraISPDeviceControlling?
    private weak var guardedInput: CameraISPInputControlling?
    private var ownedDeviceAdapter: AVFoundationDeviceAdapter?
    private var ownedInputAdapter: AVFoundationDeviceInputAdapter?
    private var cfrAppliedByGuard = false
    private var appliedDuration = CMTime.invalid
    private var lastCFRResult: CFRLockResult?

    public init(
        config: ISPGuardConfig = ISPGuardConfig(),
        systemEffects: SystemVideoEffectsControlling = SystemAVFoundationVideoEffectsController()
    ) {
        self.config = config
        self.systemEffects = systemEffects
    }

    // Convenience production entry point wrapping real AVFoundation objects.
    // Retains adapters until restoreOnTeardown() so CFR durations are restored cleanly.
    public func applySessionGuards(
        avDevice: AVCaptureDevice,
        avInput: AVCaptureDeviceInput? = nil
    ) -> ISPGuardStatusEvent {
        let deviceAdapter = AVFoundationDeviceAdapter(avDevice)
        let inputAdapter = avInput.map { AVFoundationDeviceInputAdapter($0) }
        ownedDeviceAdapter = deviceAdapter
        ownedInputAdapter = inputAdapter
        return applySessionGuardsInternal(device: deviceAdapter, input: inputAdapter)
    }

    /// Re-evaluates read-only Video Effects and telemetry on a live AVFoundation device.
    public func evaluateStatus(avDevice: AVCaptureDevice) -> ISPGuardStatusEvent {
        evaluateStatus(device: AVFoundationDeviceAdapter(avDevice))
    }

    /// Applies Center Stage disablement and CFR lock, then returns a complete structured status event.
    public func applySessionGuards(
        device: CameraISPDeviceControlling,
        input: CameraISPInputControlling? = nil
    ) -> ISPGuardStatusEvent {
        ownedDeviceAdapter = nil
        ownedInputAdapter = nil
        return applySessionGuardsInternal(device: device, input: input)
    }

    private func applySessionGuardsInternal(
        device: CameraISPDeviceControlling,
        input: CameraISPInputControlling? = nil
    ) -> ISPGuardStatusEvent {
        guardedDevice = device
        guardedInput = input

        if config.disableCenterStage {
            disableCenterStageProgrammatically()
        }

        let cfr = applyCFRLock(device: device, input: input)
        lastCFRResult = cfr

        let avLock: AVFoundationLockSnapshot
        if config.attemptBestEffortAVFoundationLock {
            avLock = attemptPostSettleAVFoundationLock(device: device)
        } else {
            avLock = readAVFoundationLockSnapshot(device: device, deferredUntilSettled: false)
        }

        return buildStatusEvent(device: device, cfr: cfr, avLock: avLock)
    }

    /// Re-evaluates Video Effects, CFR, UVC contract, and AVFoundation lock telemetry at any point during capture.
    public func evaluateStatus(
        device: CameraISPDeviceControlling,
        avLockOverride: AVFoundationLockSnapshot? = nil
    ) -> ISPGuardStatusEvent {
        var cfr = lastCFRResult ?? CFRLockResult(
            requestedFPS: config.targetFPS,
            appliedFPS: nil,
            strategy: .disabled,
            autoVideoFrameRateCleared: false,
            isLocked: false,
            reason: "CFR lock not yet applied."
        )
        if cfr.isLocked {
            let inputStillLocked = guardedInput?.isLockedVideoFrameDurationSupported == true
                && guardedInput?.activeLockedVideoFrameDuration.isValid == true
                && (!appliedDuration.isValid || CMTimeCompare(guardedInput!.activeLockedVideoFrameDuration, appliedDuration) == 0)
            let minMaxStillLocked = appliedDuration.isValid
                && device.activeVideoMinFrameDuration.isValid
                && device.activeVideoMaxFrameDuration.isValid
                && CMTimeCompare(device.activeVideoMinFrameDuration, appliedDuration) == 0
                && CMTimeCompare(device.activeVideoMaxFrameDuration, appliedDuration) == 0
            if !inputStillLocked && !minMaxStillLocked {
                cfr = CFRLockResult(
                    requestedFPS: cfr.requestedFPS,
                    appliedFPS: nil,
                    strategy: cfr.strategy,
                    autoVideoFrameRateCleared: cfr.autoVideoFrameRateCleared,
                    isLocked: false,
                    reason: "Constant frame duration lock was released by the camera or OS."
                )
            }
        }
        let avLock = avLockOverride ?? readAVFoundationLockSnapshot(device: device, deferredUntilSettled: false)
        return buildStatusEvent(device: device, cfr: cfr, avLock: avLock)
    }

    /// Capability-gated best-effort AVFoundation `.locked` probe after auto-WB/AE settle.
    /// Never claims guaranteed hardware AWB lock on macOS because RGB gain readback is unavailable.
    public func attemptPostSettleAVFoundationLock(
        device: CameraISPDeviceControlling
    ) -> AVFoundationLockSnapshot {
        if device.isAdjustingWhiteBalance || device.isAdjustingExposure {
            return readAVFoundationLockSnapshot(device: device, deferredUntilSettled: true)
        }

        var wbApplied = false
        var aeApplied = false
        do {
            try device.lockForConfiguration()
            defer { device.unlockForConfiguration() }
            if device.isWhiteBalanceLockedSupported {
                wbApplied = device.setWhiteBalanceLocked()
            }
            if device.isExposureLockedSupported {
                aeApplied = device.setExposureLocked()
            }
        } catch {
            return readAVFoundationLockSnapshot(device: device, deferredUntilSettled: false)
        }

        return AVFoundationLockSnapshot(
            wbLockSupported: device.isWhiteBalanceLockedSupported,
            wbLockApplied: wbApplied && device.isWhiteBalanceLocked,
            aeLockSupported: device.isExposureLockedSupported,
            aeLockApplied: aeApplied && device.isExposureLocked,
            isAdjustingWhiteBalance: device.isAdjustingWhiteBalance,
            isAdjustingExposure: device.isAdjustingExposure,
            deferredUntilSettled: false,
            downstreamAWBStepGuardRequired: true
        )
    }

    /// Opens macOS Control Center's Video Effects UI when explicitly triggered by user action.
    @discardableResult
    public func promptVideoEffectsUI() -> Bool {
        systemEffects.showVideoEffectsUI()
        return true
    }

    /// Cleanly restores Center Stage control mode and frame duration settings on session teardown.
    public func restoreOnTeardown() {
        guard config.restoreOnTeardown else { return }

        if let saved = savedCenterStageState {
            // Restore enabled value while still under app/cooperative control, then restore mode.
            if saved.mode == .user {
                systemEffects.isCenterStageEnabled = saved.enabled
                systemEffects.centerStageControlMode = .user
            } else {
                systemEffects.centerStageControlMode = saved.mode
                systemEffects.isCenterStageEnabled = saved.enabled
            }
            savedCenterStageState = nil
            centerStageDisabledByGuard = false
        }

        if cfrAppliedByGuard, let device = guardedDevice {
            do {
                try device.lockForConfiguration()
                defer { device.unlockForConfiguration() }
                if let input = guardedInput, input.isLockedVideoFrameDurationSupported {
                    input.activeLockedVideoFrameDuration = .invalid
                }
                device.activeVideoMinFrameDuration = .invalid
                device.activeVideoMaxFrameDuration = .invalid
            } catch {
                // Best-effort teardown restore.
            }
            cfrAppliedByGuard = false
        }

        ownedDeviceAdapter = nil
        ownedInputAdapter = nil
        guardedDevice = nil
        guardedInput = nil
        appliedDuration = .invalid
        lastCFRResult = nil
    }

    // MARK: - Private Helpers

    private func disableCenterStageProgrammatically() {
        if savedCenterStageState == nil {
            savedCenterStageState = (
                mode: systemEffects.centerStageControlMode,
                enabled: systemEffects.isCenterStageEnabled
            )
        }
        systemEffects.centerStageControlMode = .app
        systemEffects.isCenterStageEnabled = false
        centerStageDisabledByGuard = (
            systemEffects.centerStageControlMode == .app && !systemEffects.isCenterStageEnabled
        )
    }

    private func applyCFRLock(
        device: CameraISPDeviceControlling,
        input: CameraISPInputControlling?
    ) -> CFRLockResult {
        guard config.targetFPS.isFinite, config.targetFPS > 0 else {
            return CFRLockResult(
                requestedFPS: config.targetFPS,
                appliedFPS: nil,
                strategy: .disabled,
                autoVideoFrameRateCleared: false,
                isLocked: false,
                reason: "Invalid target FPS."
            )
        }

        let ranges = device.supportedFrameRateRanges
        let exactSupported = ranges.contains { $0.supports(fps: config.targetFPS) }
        let selectedFPS: Double
        let isFallback: Bool

        if exactSupported {
            selectedFPS = config.targetFPS
            isFallback = false
        } else if config.allowFallbackCFR,
                  let fallback = chooseFallbackFPS(ranges: ranges, targetFPS: config.targetFPS) {
            selectedFPS = fallback
            isFallback = true
        } else {
            return CFRLockResult(
                requestedFPS: config.targetFPS,
                appliedFPS: nil,
                strategy: .unsupported,
                autoVideoFrameRateCleared: false,
                isLocked: false,
                reason: "Active format does not support target \(formatFPS(config.targetFPS)) fps."
            )
        }

        let targetDuration = device.listedFrameDuration(closestTo: cmTimeForFPS(selectedFPS))
        appliedDuration = .invalid
        var clearedAutoVFR = false

        do {
            try device.lockForConfiguration()
            defer { device.unlockForConfiguration() }

            // Critical macOS 15+ guard: only clear autoVideoFrameRateEnabled when supported & enabled.
            if device.isAutoVideoFrameRateSupported && device.isAutoVideoFrameRateEnabled {
                device.isAutoVideoFrameRateEnabled = false
                clearedAutoVFR = true
            }

            if let input = input,
               input.isLockedVideoFrameDurationSupported,
               device.minSupportedLockedVideoFrameDuration.isValid,
               CMTimeCompare(targetDuration, device.minSupportedLockedVideoFrameDuration) >= 0 {
                input.activeLockedVideoFrameDuration = targetDuration
                appliedDuration = targetDuration
                cfrAppliedByGuard = true
                return CFRLockResult(
                    requestedFPS: config.targetFPS,
                    appliedFPS: selectedFPS,
                    strategy: isFallback ? .fallbackSupportedFPS : .lockedInputFrameDuration,
                    autoVideoFrameRateCleared: clearedAutoVFR,
                    isLocked: true,
                    reason: isFallback
                        ? "Target \(formatFPS(config.targetFPS)) fps unsupported; locked input CFR at \(formatFPS(selectedFPS)) fps."
                        : "Locked exact input frame duration at \(formatFPS(selectedFPS)) fps."
                )
            }

            device.activeVideoMinFrameDuration = targetDuration
            device.activeVideoMaxFrameDuration = targetDuration
            appliedDuration = targetDuration
            cfrAppliedByGuard = true
            return CFRLockResult(
                requestedFPS: config.targetFPS,
                appliedFPS: selectedFPS,
                strategy: isFallback ? .fallbackSupportedFPS : .minMaxFrameDuration,
                autoVideoFrameRateCleared: clearedAutoVFR,
                isLocked: true,
                reason: isFallback
                    ? "Target \(formatFPS(config.targetFPS)) fps unsupported; locked min/max CFR at \(formatFPS(selectedFPS)) fps."
                    : "Locked activeVideoMin/MaxFrameDuration at \(formatFPS(selectedFPS)) fps."
            )
        } catch {
            return CFRLockResult(
                requestedFPS: config.targetFPS,
                appliedFPS: nil,
                strategy: .lockFailed,
                autoVideoFrameRateCleared: clearedAutoVFR,
                isLocked: false,
                reason: "Failed to acquire device.lockForConfiguration(): \(error.localizedDescription)"
            )
        }
    }

    private func chooseFallbackFPS(ranges: [FrameRateRangeSpec], targetFPS: Double) -> Double? {
        guard !ranges.isEmpty else { return nil }
        // Prefer the highest supported FPS <= targetFPS; otherwise lowest maxFrameRate above target.
        var bestBelowOrEqual: Double?
        var closestAbove: Double?

        for r in ranges where r.maxFrameRate > 0 && r.minFrameRate > 0 {
            if r.minFrameRate <= targetFPS {
                let candidate = min(r.maxFrameRate, targetFPS)
                if bestBelowOrEqual == nil || candidate > bestBelowOrEqual! {
                    bestBelowOrEqual = candidate
                }
            } else {
                let candidate = r.minFrameRate
                if closestAbove == nil || candidate < closestAbove! {
                    closestAbove = candidate
                }
            }
        }
        return bestBelowOrEqual ?? closestAbove
    }

    private func cmTimeForFPS(_ fps: Double) -> CMTime {
        let rounded = fps.rounded()
        if abs(fps - rounded) < 1e-6 && rounded >= 1.0 && rounded <= 1000.0 {
            return CMTime(value: 1, timescale: CMTimeScale(Int32(rounded)))
        }
        return CMTime(value: 1_000, timescale: CMTimeScale(Int32((fps * 1_000.0).rounded())))
    }

    private func formatFPS(_ fps: Double) -> String {
        if abs(fps - fps.rounded()) < 1e-4 {
            return String(Int(fps.rounded()))
        }
        return String(format: "%.2f", fps)
    }

    private func readAVFoundationLockSnapshot(
        device: CameraISPDeviceControlling,
        deferredUntilSettled: Bool
    ) -> AVFoundationLockSnapshot {
        AVFoundationLockSnapshot(
            wbLockSupported: device.isWhiteBalanceLockedSupported,
            wbLockApplied: device.isWhiteBalanceLocked,
            aeLockSupported: device.isExposureLockedSupported,
            aeLockApplied: device.isExposureLocked,
            isAdjustingWhiteBalance: device.isAdjustingWhiteBalance,
            isAdjustingExposure: device.isAdjustingExposure,
            deferredUntilSettled: deferredUntilSettled,
            downstreamAWBStepGuardRequired: true
        )
    }

    private func buildStatusEvent(
        device: CameraISPDeviceControlling,
        cfr: CFRLockResult,
        avLock: AVFoundationLockSnapshot
    ) -> ISPGuardStatusEvent {
        let effects = VideoEffectsSnapshot(
            centerStageControlMode: systemEffects.centerStageControlMode,
            centerStageEnabled: systemEffects.isCenterStageEnabled,
            centerStageActive: device.isCenterStageActive,
            centerStageDisabledProgrammatically: centerStageDisabledByGuard,
            studioLightEnabled: systemEffects.isStudioLightEnabled,
            studioLightActive: device.isStudioLightActive,
            portraitEffectEnabled: systemEffects.isPortraitEffectEnabled,
            portraitEffectActive: device.isPortraitEffectActive,
            backgroundReplacementEnabled: systemEffects.isBackgroundReplacementEnabled,
            backgroundReplacementActive: device.isBackgroundReplacementActive,
            reactionEffectsEnabled: systemEffects.reactionEffectsEnabled,
            reactionEffectGesturesEnabled: systemEffects.reactionEffectGesturesEnabled,
            reactionEffectsInProgressCount: device.reactionEffectsInProgressCount
        )

        // Ordered by rPPG luminance/chrominance distortion severity.
        var distorting: [String] = []
        var humanNames: [String] = []
        if effects.studioLightActive {
            distorting.append("studio_light")
            humanNames.append("Studio Light")
        }
        if effects.portraitEffectActive {
            distorting.append("portrait_effect")
            humanNames.append("Portrait")
        }
        if effects.backgroundReplacementActive {
            distorting.append("background_replacement")
            humanNames.append("Background")
        }
        if effects.reactionEffectsInProgressCount > 0 {
            distorting.append("reaction_in_progress")
            humanNames.append("Reactions")
        }
        if effects.centerStageActive {
            distorting.append("center_stage")
            humanNames.append("Center Stage")
        }

        let hasDegradingEffect = effects.studioLightActive || effects.portraitEffectActive
        let hasWarningEffect = effects.backgroundReplacementActive
            || effects.reactionEffectsInProgressCount > 0
            || effects.centerStageActive
        let hasUserControlledDistortingEffect = effects.studioLightActive
            || effects.portraitEffectActive
            || effects.backgroundReplacementActive
            || effects.reactionEffectsInProgressCount > 0
            || effects.centerStageActive

        let severity: ISPGuardSeverity
        if hasDegradingEffect {
            severity = .degraded
        } else if hasWarningEffect || cfr.strategy == .lockFailed || cfr.strategy == .unsupported {
            severity = .warning
        } else if effects.reactionEffectGesturesEnabled || cfr.strategy == .fallbackSupportedFPS {
            severity = .advisory
        } else {
            severity = .ok
        }

        let shouldPromptUI = hasUserControlledDistortingEffect
        let systemUIAction = shouldPromptUI ? Self.videoEffectsUIAction : nil
        let infoPlistHint = effects.reactionEffectGesturesEnabled ? Self.reactionsInfoPlistHint : nil

        let guidance: String
        if hasDegradingEffect {
            guidance = "\(humanNames.joined(separator: " / ")) is active and distorts facial luminance and skin-tone chroma. Open Control Center → Video Effects to turn it off."
        } else if hasWarningEffect {
            guidance = "\(humanNames.joined(separator: " / ")) is active and can disturb facial rPPG tracking. Open Control Center → Video Effects to turn it off."
        } else if cfr.strategy == .lockFailed || cfr.strategy == .unsupported {
            guidance = "Camera Video Effects look clean, but constant frame duration could not be locked (\(cfr.reason))."
        } else if effects.reactionEffectGesturesEnabled {
            guidance = "Capture effects are clear; disable hand-gesture Reactions in Video Effects or Info.plist to prevent accidental overlays."
        } else {
            guidance = "Camera hygiene ready: Center Stage disabled, constant frame duration locked, and no distorting Video Effects active."
        }

        let uvcContract = UVCProfileRegistry.buildContract(
            deviceClass: device.deviceClass,
            modelID: device.modelID,
            config: config
        )

        return ISPGuardStatusEvent(
            schemaVersion: Self.schemaVersion,
            deviceID: device.uniqueID,
            deviceName: device.localizedName,
            deviceClass: device.deviceClass,
            severity: severity,
            activeDistortingEffects: distorting,
            shouldPromptVideoEffectsUI: shouldPromptUI,
            systemUIAction: systemUIAction,
            userGuidance: guidance,
            infoPlistHint: infoPlistHint,
            effects: effects,
            cfr: cfr,
            uvcContract: uvcContract,
            avfoundationLock: avLock
        )
    }
}

// MARK: - C-ABI Prototype Helpers (Mirroring mac_app/Camera.swift Conventions)

/// Prompts macOS Control Center Video Effects popover directly via AVFoundation.
/// Returns 1 when invoked.
@_cdecl("isp_guard_prompt_video_effects_ui")
public func ispGuardPromptVideoEffectsUI() -> Int32 {
    AVCaptureDevice.showSystemUserInterface(.videoEffects)
    return 1
}

/// Pure offline synthetic C-ABI entrypoint returning a JSON-encoded ISPGuardStatusEvent
/// for Python↔Swift contract verification without touching any physical camera.
@_cdecl("isp_guard_evaluate_synthetic_json")
public func ispGuardEvaluateSyntheticJSON(
    _ scenarioCString: UnsafePointer<CChar>,
    _ buffer: UnsafeMutablePointer<UInt8>,
    _ capacity: Int
) -> Int {
    let scenario = String(cString: scenarioCString)
    let event = SyntheticScenarioFactory.evaluate(scenario: scenario)
    guard let data = try? event.toJSONData(prettyPrinted: false), data.count <= capacity else {
        return 0
    }
    data.copyBytes(to: buffer, count: data.count)
    return data.count
}

// MARK: - Deterministic Offline Synthetic Scenarios (No Physical Camera Access)

public enum SyntheticScenarioFactory {
    private final class OfflineEffectsController: SystemVideoEffectsControlling {
        var centerStageControlMode: CenterStageModeValue = .user
        var isCenterStageEnabled = true
        var isStudioLightEnabled = false
        var isPortraitEffectEnabled = false
        var isBackgroundReplacementEnabled = false
        var reactionEffectsEnabled = false
        var reactionEffectGesturesEnabled = false
        var promptCount = 0
        func showVideoEffectsUI() { promptCount += 1 }
    }

    private final class OfflineDevice: CameraISPDeviceControlling {
        let uniqueID: String
        let localizedName: String
        let modelID: String
        let deviceClass: CameraDeviceClass
        var isCenterStageActive = false
        var isStudioLightActive = false
        var isPortraitEffectActive = false
        var isBackgroundReplacementActive = false
        var reactionEffectsInProgressCount = 0
        var supportedFrameRateRanges: [FrameRateRangeSpec] = [FrameRateRangeSpec(minFrameRate: 15, maxFrameRate: 30)]
        var isAutoVideoFrameRateSupported = true
        var isAutoVideoFrameRateEnabled = true
        var activeVideoMinFrameDuration: CMTime = .invalid
        var activeVideoMaxFrameDuration: CMTime = .invalid
        var minSupportedLockedVideoFrameDuration: CMTime = .invalid
        var isWhiteBalanceLockedSupported = false
        var isWhiteBalanceLocked = false
        var isAdjustingWhiteBalance = false
        var isExposureLockedSupported = false
        var isExposureLocked = false
        var isAdjustingExposure = false

        init(uniqueID: String, localizedName: String, modelID: String, deviceClass: CameraDeviceClass) {
            self.uniqueID = uniqueID
            self.localizedName = localizedName
            self.modelID = modelID
            self.deviceClass = deviceClass
        }

        func listedFrameDuration(closestTo duration: CMTime) -> CMTime { duration }
        func lockForConfiguration() throws {}
        func unlockForConfiguration() {}
        func setWhiteBalanceLocked() -> Bool {
            guard isWhiteBalanceLockedSupported else { return false }
            isWhiteBalanceLocked = true
            return true
        }
        func setExposureLocked() -> Bool {
            guard isExposureLockedSupported else { return false }
            isExposureLocked = true
            return true
        }
    }

    public static func evaluate(scenario: String) -> ISPGuardStatusEvent {
        let effects = OfflineEffectsController()
        let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)

        switch scenario {
        case "builtin_studio_light":
            effects.isStudioLightEnabled = true
            let dev = OfflineDevice(
                uniqueID: "builtin-facetime-hd",
                localizedName: "MacBook Pro Camera",
                modelID: "AppleH13CamIn",
                deviceClass: .builtIn
            )
            dev.isStudioLightActive = true
            return guardObj.applySessionGuards(device: dev)

        case "builtin_portrait_and_bg":
            effects.isPortraitEffectEnabled = true
            effects.isBackgroundReplacementEnabled = true
            let dev = OfflineDevice(
                uniqueID: "builtin-facetime-hd",
                localizedName: "MacBook Pro Camera",
                modelID: "AppleH13CamIn",
                deviceClass: .builtIn
            )
            dev.isPortraitEffectActive = true
            dev.isBackgroundReplacementActive = true
            return guardObj.applySessionGuards(device: dev)

        case "builtin_reactions_active":
            effects.reactionEffectsEnabled = true
            effects.reactionEffectGesturesEnabled = true
            let dev = OfflineDevice(
                uniqueID: "builtin-facetime-hd",
                localizedName: "MacBook Pro Camera",
                modelID: "AppleH13CamIn",
                deviceClass: .builtIn
            )
            dev.reactionEffectsInProgressCount = 1
            return guardObj.applySessionGuards(device: dev)

        case "external_logitech_brio":
            let dev = OfflineDevice(
                uniqueID: "usb-brio-1",
                localizedName: "Logitech BRIO",
                modelID: "UVC Camera VendorID_1133 ProductID_2142",
                deviceClass: .externalUVC
            )
            return guardObj.applySessionGuards(device: dev)

        case "continuity_iphone":
            let dev = OfflineDevice(
                uniqueID: "continuity-iphone-1",
                localizedName: "iPhone Camera",
                modelID: "iPhone Continuity Camera",
                deviceClass: .continuity
            )
            return guardObj.applySessionGuards(device: dev)

        default:
            let dev = OfflineDevice(
                uniqueID: "builtin-facetime-hd",
                localizedName: "MacBook Pro Camera",
                modelID: "AppleH13CamIn",
                deviceClass: .builtIn
            )
            return guardObj.applySessionGuards(device: dev)
        }
    }
}
