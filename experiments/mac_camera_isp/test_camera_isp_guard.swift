import CoreMedia
import Foundation

// Offline synthetic unit test suite for CameraISPGuard.swift (T-S1 .. T-S14).
// Uses mock protocol conformers only — zero physical camera discovery, open, or capture.

private enum TestFailure: Error, CustomStringConvertible {
    case assertion(String)
    var description: String {
        switch self {
        case .assertion(let msg): return msg
        }
    }
}

private func expect(_ condition: @autoclosure () -> Bool, _ message: String) throws {
    if !condition() {
        throw TestFailure.assertion(message)
    }
}

private func expectEqual<T: Equatable>(_ actual: T, _ expected: T, _ label: String) throws {
    if actual != expected {
        throw TestFailure.assertion("\(label): expected \(expected), got \(actual)")
    }
}

// MARK: - Strict Offline Mocks

private final class MockSystemEffects: SystemVideoEffectsControlling {
    var centerStageControlMode: CenterStageModeValue = .user
    private var _centerStageEnabled: Bool = true
    var isCenterStageEnabled: Bool {
        get { _centerStageEnabled }
        set {
            if centerStageControlMode == .user {
                illegalOperations.append("wrote isCenterStageEnabled while centerStageControlMode == .user")
            }
            _centerStageEnabled = newValue
        }
    }
    var isStudioLightEnabled: Bool = false
    var isPortraitEffectEnabled: Bool = false
    var isBackgroundReplacementEnabled: Bool = false
    var reactionEffectsEnabled: Bool = false
    var reactionEffectGesturesEnabled: Bool = false
    var showVideoEffectsUICount: Int = 0
    var illegalOperations: [String] = []

    init(mode: CenterStageModeValue = .user, centerStageEnabled: Bool = true) {
        self.centerStageControlMode = mode
        self._centerStageEnabled = centerStageEnabled
    }

    func showVideoEffectsUI() {
        showVideoEffectsUICount += 1
    }
}

private final class MockInput: CameraISPInputControlling {
    var isLockedVideoFrameDurationSupported: Bool = false
    var activeLockedVideoFrameDuration: CMTime = .invalid {
        didSet {
            setLockedDurationCalls.append(activeLockedVideoFrameDuration)
        }
    }
    var setLockedDurationCalls: [CMTime] = []
}

private final class MockDevice: CameraISPDeviceControlling {
    enum LockError: Error, LocalizedError {
        case busy
        var errorDescription: String? { "Simulated lockForConfiguration busy error" }
    }

    var uniqueID: String
    var localizedName: String
    var modelID: String
    var deviceClass: CameraDeviceClass

    var isCenterStageActive: Bool = false
    var isStudioLightActive: Bool = false
    var isPortraitEffectActive: Bool = false
    var isBackgroundReplacementActive: Bool = false
    var reactionEffectsInProgressCount: Int = 0

    var supportedFrameRateRanges: [FrameRateRangeSpec] = [
        FrameRateRangeSpec(minFrameRate: 15.0, maxFrameRate: 30.0)
    ]
    var isAutoVideoFrameRateSupported: Bool = true
    private var _autoVFR: Bool = false
    var isAutoVideoFrameRateEnabled: Bool {
        get { _autoVFR }
        set {
            autoVFRWriteCount += 1
            if !isAutoVideoFrameRateSupported {
                illegalOperations.append("wrote isAutoVideoFrameRateEnabled when unsupported")
            }
            operationLog.append("setAutoVFR=\(newValue)")
            _autoVFR = newValue
        }
    }

    var _minDur: CMTime = .invalid
    var activeVideoMinFrameDuration: CMTime {
        get { _minDur }
        set {
            if !isLocked { illegalOperations.append("setMinDuration without lock") }
            if _autoVFR && newValue.isValid {
                illegalOperations.append("setMinDuration while autoVideoFrameRateEnabled==true")
            }
            operationLog.append("setMinDuration")
            _minDur = newValue
        }
    }

    var _maxDur: CMTime = .invalid
    var activeVideoMaxFrameDuration: CMTime {
        get { _maxDur }
        set {
            if !isLocked { illegalOperations.append("setMaxDuration without lock") }
            if _autoVFR && newValue.isValid {
                illegalOperations.append("setMaxDuration while autoVideoFrameRateEnabled==true")
            }
            operationLog.append("setMaxDuration")
            _maxDur = newValue
        }
    }

    var minSupportedLockedVideoFrameDuration: CMTime = .invalid

    var isWhiteBalanceLockedSupported: Bool = false
    var isWhiteBalanceLocked: Bool = false
    var isAdjustingWhiteBalance: Bool = false
    var isExposureLockedSupported: Bool = false
    var isExposureLocked: Bool = false
    var isAdjustingExposure: Bool = false

    var failLockForConfiguration: Bool = false
    var isLocked: Bool = false
    var lockCount: Int = 0
    var unlockCount: Int = 0
    var autoVFRWriteCount: Int = 0
    var operationLog: [String] = []
    var illegalOperations: [String] = []

    init(
        uniqueID: String = "builtin-facetime-hd",
        localizedName: String = "MacBook Pro Camera",
        modelID: String = "AppleH13CamIn",
        deviceClass: CameraDeviceClass = .builtIn,
        autoVFREnabled: Bool = false
    ) {
        self.uniqueID = uniqueID
        self.localizedName = localizedName
        self.modelID = modelID
        self.deviceClass = deviceClass
        self._autoVFR = autoVFREnabled
    }

    func lockForConfiguration() throws {
        if failLockForConfiguration {
            throw LockError.busy
        }
        isLocked = true
        lockCount += 1
    }

    func unlockForConfiguration() {
        isLocked = false
        unlockCount += 1
    }

    func setWhiteBalanceLocked() -> Bool {
        guard isLocked, isWhiteBalanceLockedSupported else { return false }
        isWhiteBalanceLocked = true
        return true
    }

    func setExposureLocked() -> Bool {
        guard isLocked, isExposureLockedSupported else { return false }
        isExposureLocked = true
        return true
    }
}

// MARK: - Preregistered Test Vectors (T-S1 .. T-S14)

private func testTS1_BuiltInNominal() throws {
    let effects = MockSystemEffects()
    let device = MockDevice(autoVFREnabled: false)
    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)

    let event = guardObj.applySessionGuards(device: device)

    try expectEqual(effects.centerStageControlMode, .app, "centerStageControlMode")
    try expectEqual(effects.isCenterStageEnabled, false, "isCenterStageEnabled")
    try expectEqual(event.effects.centerStageDisabledProgrammatically, true, "centerStageDisabledProgrammatically")
    try expectEqual(event.cfr.isLocked, true, "cfr.isLocked")
    try expectEqual(event.cfr.appliedFPS, 30.0, "cfr.appliedFPS")
    try expectEqual(event.cfr.strategy, .minMaxFrameDuration, "cfr.strategy")
    try expectEqual(event.severity, .ok, "severity")
    try expectEqual(event.shouldPromptVideoEffectsUI, false, "shouldPromptVideoEffectsUI")
    try expectEqual(event.systemUIAction, nil, "systemUIAction")
    try expectEqual(event.uvcContract.uvcControlEligible, false, "uvcControlEligible")
    try expectEqual(event.uvcContract.hardwareAWBLockGuaranteed, false, "hardwareAWBLockGuaranteed")
    try expectEqual(event.uvcContract.downstreamAWBStepGuardRequired, true, "downstreamAWBStepGuardRequired")
    try expectEqual(device.illegalOperations, [], "illegalOperations")
    try expectEqual(effects.illegalOperations, [], "effects.illegalOperations")
    try expectEqual(device.lockCount, device.unlockCount, "balanced lock/unlock")
}

private func testTS2_CenterStageRestoreOnTeardown() throws {
    let effects = MockSystemEffects(mode: .user, centerStageEnabled: true)
    let device = MockDevice()
    let guardObj = CameraISPGuard(config: ISPGuardConfig(restoreOnTeardown: true), systemEffects: effects)

    _ = guardObj.applySessionGuards(device: device)
    try expectEqual(effects.centerStageControlMode, .app, "during session controlMode")
    try expectEqual(effects.isCenterStageEnabled, false, "during session enabled")

    guardObj.restoreOnTeardown()
    try expectEqual(effects.centerStageControlMode, .user, "restored controlMode")
    try expectEqual(effects.illegalOperations, [], "no illegal Center Stage writes in .user mode")
    try expect(!device.activeVideoMinFrameDuration.isValid, "min duration reset to invalid")
    try expect(!device.activeVideoMaxFrameDuration.isValid, "max duration reset to invalid")

    // Also verify cooperative mode restores both mode and enabled flag.
    let effectsCoop = MockSystemEffects(mode: .cooperative, centerStageEnabled: true)
    let guardCoop = CameraISPGuard(config: ISPGuardConfig(restoreOnTeardown: true), systemEffects: effectsCoop)
    _ = guardCoop.applySessionGuards(device: MockDevice())
    guardCoop.restoreOnTeardown()
    try expectEqual(effectsCoop.centerStageControlMode, .cooperative, "restored cooperative mode")
    try expectEqual(effectsCoop.isCenterStageEnabled, true, "restored cooperative enabled")
    try expectEqual(effectsCoop.illegalOperations, [], "no illegal Center Stage writes in cooperative mode")
}

private func testTS3_StudioLightActiveDegraded() throws {
    let effects = MockSystemEffects()
    effects.isStudioLightEnabled = true
    let device = MockDevice()
    device.isStudioLightActive = true
    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)

    let event = guardObj.applySessionGuards(device: device)
    try expectEqual(event.severity, .degraded, "severity")
    try expectEqual(event.activeDistortingEffects, ["studio_light"], "activeDistortingEffects")
    try expectEqual(event.shouldPromptVideoEffectsUI, true, "shouldPromptVideoEffectsUI")
    try expectEqual(event.systemUIAction, "showSystemUserInterface(.videoEffects)", "systemUIAction")
    try expect(event.userGuidance.contains("Studio Light"), "guidance names Studio Light")
    try expectEqual(effects.showVideoEffectsUICount, 0, "never auto-spam Control Center UI")
}

private func testTS4_CombinedEffectsAndExplicitPrompt() throws {
    let effects = MockSystemEffects()
    effects.isStudioLightEnabled = true
    effects.isPortraitEffectEnabled = true
    effects.isBackgroundReplacementEnabled = true
    let device = MockDevice()
    device.isStudioLightActive = true
    device.isPortraitEffectActive = true
    device.isBackgroundReplacementActive = true

    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)
    let event = guardObj.applySessionGuards(device: device)

    try expectEqual(event.severity, .degraded, "severity")
    try expectEqual(
        event.activeDistortingEffects,
        ["studio_light", "portrait_effect", "background_replacement"],
        "ordered distorting effects"
    )
    try expectEqual(event.shouldPromptVideoEffectsUI, true, "shouldPromptVideoEffectsUI")
    try expect(guardObj.promptVideoEffectsUI(), "promptVideoEffectsUI returns true")
    try expectEqual(effects.showVideoEffectsUICount, 1, "invoked exactly once")
}

private func testTS5_ReactionsAdvisoryVsActiveWarning() throws {
    let effects = MockSystemEffects()
    effects.reactionEffectsEnabled = true
    effects.reactionEffectGesturesEnabled = true
    let device = MockDevice()
    device.reactionEffectsInProgressCount = 0

    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)
    let advisoryEvent = guardObj.applySessionGuards(device: device)

    try expectEqual(advisoryEvent.severity, .advisory, "gesture-only severity")
    try expectEqual(advisoryEvent.shouldPromptVideoEffectsUI, false, "gesture-only does not force UI prompt")
    try expectEqual(
        advisoryEvent.infoPlistHint,
        "NSCameraReactionEffectGesturesEnabledDefault = false",
        "infoPlistHint"
    )

    device.reactionEffectsInProgressCount = 1
    let activeEvent = guardObj.evaluateStatus(device: device)
    try expectEqual(activeEvent.severity, .warning, "active reaction severity")
    try expectEqual(activeEvent.activeDistortingEffects, ["reaction_in_progress"], "active reaction list")
    try expectEqual(activeEvent.shouldPromptVideoEffectsUI, true, "active reaction prompts UI")
}

private func testTS6_CFRAutoVideoFrameRateClearedFirst() throws {
    let effects = MockSystemEffects()
    let device = MockDevice(autoVFREnabled: true)
    device.isAutoVideoFrameRateSupported = true
    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)

    let event = guardObj.applySessionGuards(device: device)
    try expectEqual(event.cfr.autoVideoFrameRateCleared, true, "autoVideoFrameRateCleared")
    try expectEqual(event.cfr.isLocked, true, "cfr.isLocked")
    try expectEqual(device.isAutoVideoFrameRateEnabled, false, "autoVFR disabled")
    try expectEqual(device.illegalOperations, [], "no ordering violations")
    try expectEqual(
        device.operationLog,
        ["setAutoVFR=false", "setMinDuration", "setMaxDuration"],
        "strict clear-before-set order"
    )
}

private func testTS7_CFRAutoVideoFrameRateUnsupportedNotWritten() throws {
    let effects = MockSystemEffects()
    let device = MockDevice(autoVFREnabled: false)
    device.isAutoVideoFrameRateSupported = false
    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)

    let event = guardObj.applySessionGuards(device: device)
    try expectEqual(event.cfr.isLocked, true, "cfr.isLocked")
    try expectEqual(event.cfr.autoVideoFrameRateCleared, false, "autoVideoFrameRateCleared")
    try expectEqual(device.autoVFRWriteCount, 0, "must not write autoVideoFrameRateEnabled when unsupported")
    try expectEqual(device.illegalOperations, [], "illegalOperations")
}

private func testTS8_CFRMacOS26LockedInputPreferenceAndGuard() throws {
    let effects = MockSystemEffects()
    let device = MockDevice()
    device.minSupportedLockedVideoFrameDuration = CMTime(value: 1, timescale: 60)
    let input = MockInput()
    input.isLockedVideoFrameDurationSupported = true

    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: effects)
    let lockedEvent = guardObj.applySessionGuards(device: device, input: input)
    try expectEqual(lockedEvent.cfr.strategy, .lockedInputFrameDuration, "prefers locked input duration")
    try expectEqual(lockedEvent.cfr.isLocked, true, "cfr.isLocked")
    try expectEqual(input.setLockedDurationCalls.count, 1, "wrote activeLockedVideoFrameDuration")
    try expectEqual(
        CMTimeCompare(input.activeLockedVideoFrameDuration, CMTime(value: 1, timescale: 30)),
        0,
        "exact 1/30s duration"
    )

    // Now test guard when minSupportedLockedVideoFrameDuration is .invalid (would throw NSInvalidArgumentException!)
    let deviceInvalidMin = MockDevice()
    deviceInvalidMin.minSupportedLockedVideoFrameDuration = .invalid
    let input2 = MockInput()
    input2.isLockedVideoFrameDurationSupported = true

    let guard2 = CameraISPGuard(config: ISPGuardConfig(), systemEffects: MockSystemEffects())
    let fallbackEvent = guard2.applySessionGuards(device: deviceInvalidMin, input: input2)
    try expectEqual(fallbackEvent.cfr.strategy, .minMaxFrameDuration, "falls back cleanly when min duration invalid")
    try expectEqual(input2.setLockedDurationCalls.count, 0, "must not write activeLockedVideoFrameDuration when min invalid")
}

private func testTS9_CFRUnsupportedTargetFPSFallbackAndStrict() throws {
    let device = MockDevice()
    device.supportedFrameRateRanges = [FrameRateRangeSpec(minFrameRate: 15.0, maxFrameRate: 24.0)]

    let fallbackGuard = CameraISPGuard(
        config: ISPGuardConfig(targetFPS: 30.0, allowFallbackCFR: true),
        systemEffects: MockSystemEffects()
    )
    let fbEvent = fallbackGuard.applySessionGuards(device: device)
    try expectEqual(fbEvent.cfr.strategy, .fallbackSupportedFPS, "fallback strategy")
    try expectEqual(fbEvent.cfr.appliedFPS, 24.0, "fallback 24 fps")
    try expectEqual(fbEvent.cfr.isLocked, true, "fallback locked")
    try expectEqual(fbEvent.severity, .advisory, "fallback advisory severity")

    let strictDevice = MockDevice()
    strictDevice.supportedFrameRateRanges = [FrameRateRangeSpec(minFrameRate: 15.0, maxFrameRate: 24.0)]
    let strictGuard = CameraISPGuard(
        config: ISPGuardConfig(targetFPS: 30.0, allowFallbackCFR: false),
        systemEffects: MockSystemEffects()
    )
    let strictEvent = strictGuard.applySessionGuards(device: strictDevice)
    try expectEqual(strictEvent.cfr.strategy, .unsupported, "strict unsupported strategy")
    try expectEqual(strictEvent.cfr.isLocked, false, "strict not locked")
    try expectEqual(strictEvent.cfr.appliedFPS, nil, "strict appliedFPS nil")
    try expectEqual(strictDevice.operationLog, [], "no invalid CMTime writes")
}

private func testTS10_CFRLockForConfigurationFailure() throws {
    let device = MockDevice()
    device.failLockForConfiguration = true
    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: MockSystemEffects())

    let event = guardObj.applySessionGuards(device: device)
    try expectEqual(event.cfr.strategy, .lockFailed, "lockFailed strategy")
    try expectEqual(event.cfr.isLocked, false, "not locked")
    try expectEqual(event.severity, .warning, "warning severity")
    try expectEqual(device.operationLog, [], "no mutations on lock failure")
}

private func testTS11_ExternalUVCLogitechBrioContract() throws {
    let device = MockDevice(
        uniqueID: "usb-brio-1",
        localizedName: "Logitech BRIO",
        modelID: "UVC Camera VendorID_1133 ProductID_2142",
        deviceClass: .externalUVC
    )
    let guardObj = CameraISPGuard(
        config: ISPGuardConfig(mainsFrequencyHz: 60, settleWarmupMs: 1500),
        systemEffects: MockSystemEffects()
    )
    let event = guardObj.applySessionGuards(device: device)
    let uvc = event.uvcContract

    try expectEqual(uvc.deviceClass, .externalUVC, "deviceClass")
    try expectEqual(uvc.vendorIDHex, "0x046d", "vendorIDHex")
    try expectEqual(uvc.productIDHex, "0x085e", "productIDHex")
    try expectEqual(uvc.knownProfileName, "Logitech Brio", "knownProfileName")
    try expectEqual(uvc.uvcControlEligible, true, "uvcControlEligible")
    try expectEqual(uvc.hardwareAWBLockGuaranteed, false, "never guaranteed before execution/readback")
    try expectEqual(uvc.downstreamAWBStepGuardRequired, true, "downstream guard required")
    try expectEqual(uvc.requiresNonExclusiveIOKitControl, true, "non-exclusive IOKit")
    try expectEqual(uvc.appSandboxCompatible, false, "not strict App Sandbox")
    try expectEqual(uvc.restoreAutoOnClose, true, "restoreAutoOnClose")
    try expectEqual(uvc.lockSequence.count, 7, "7-step UVC lock sequence")
    try expectEqual(uvc.lockSequence[1].control, "auto-exposure-priority", "step 2 disables low-light FPS drop")
    try expectEqual(uvc.lockSequence[2].control, "auto-exposure-mode", "step 3 sets manual exposure")
}

private func testTS12_LogitechC920GenericUVCAndContinuityRejection() throws {
    let c920 = MockDevice(
        uniqueID: "usb-c920",
        localizedName: "HD Pro Webcam C920",
        modelID: "UVC Camera VendorID_1133 ProductID_2093",
        deviceClass: .externalUVC
    )
    let guardObj = CameraISPGuard(config: ISPGuardConfig(mainsFrequencyHz: 50), systemEffects: MockSystemEffects())
    let c920Event = guardObj.applySessionGuards(device: c920)
    try expectEqual(c920Event.uvcContract.knownProfileName, "Logitech C920", "C920 profile")
    try expectEqual(c920Event.uvcContract.vendorIDHex, "0x046d", "C920 VID")
    try expectEqual(c920Event.uvcContract.productIDHex, "0x082d", "C920 PID")
    try expect(c920Event.uvcContract.lockSequence[6].valueHint.contains("50 Hz"), "50 Hz mains freq")

    let genericUVC = MockDevice(
        uniqueID: "usb-generic",
        localizedName: "Generic 1080p Webcam",
        modelID: "UVC Camera VendorID_9999 ProductID_1001",
        deviceClass: .externalUVC
    )
    let genericEvent = guardObj.applySessionGuards(device: genericUVC)
    try expectEqual(genericEvent.uvcContract.uvcControlEligible, true, "generic external UVC eligible")
    try expectEqual(genericEvent.uvcContract.knownProfileName, nil, "generic profile nil")

    let continuity = MockDevice(
        uniqueID: "continuity-1",
        localizedName: "iPhone Camera",
        modelID: "iPhone Continuity Camera",
        deviceClass: .continuity
    )
    let contEvent = guardObj.applySessionGuards(device: continuity)
    try expectEqual(contEvent.deviceClass, .continuity, "continuity class")
    try expectEqual(contEvent.uvcContract.uvcControlEligible, false, "continuity NOT UVC eligible")
    try expectEqual(contEvent.uvcContract.hardwareAWBLockGuaranteed, false, "continuity never guarantees lock")
    try expectEqual(contEvent.uvcContract.lockSequence.count, 0, "continuity empty UVC sequence")
}

private func testTS13_SettleGatedAVFoundationLockProbe() throws {
    let device = MockDevice()
    device.isWhiteBalanceLockedSupported = true
    device.isExposureLockedSupported = true
    device.isAdjustingWhiteBalance = true

    let guardObj = CameraISPGuard(config: ISPGuardConfig(), systemEffects: MockSystemEffects())
    let deferred = guardObj.attemptPostSettleAVFoundationLock(device: device)
    try expectEqual(deferred.deferredUntilSettled, true, "deferred while adjusting WB")
    try expectEqual(deferred.wbLockApplied, false, "not locked while adjusting")
    try expectEqual(deferred.downstreamAWBStepGuardRequired, true, "downstream guard always required")

    device.isAdjustingWhiteBalance = false
    device.isAdjustingExposure = false
    let settled = guardObj.attemptPostSettleAVFoundationLock(device: device)
    try expectEqual(settled.deferredUntilSettled, false, "not deferred once settled")
    try expectEqual(settled.wbLockApplied, true, "WB locked when supported & settled")
    try expectEqual(settled.aeLockApplied, true, "AE locked when supported & settled")
    try expectEqual(settled.downstreamAWBStepGuardRequired, true, "downstream guard remains true even after .locked")
}

private func testTS14_StrictJSONRoundTrip() throws {
    let event = SyntheticScenarioFactory.evaluate(scenario: "external_logitech_brio")
    let data = try event.toJSONData(prettyPrinted: false)
    let decoded = try JSONDecoder().decode(ISPGuardStatusEvent.self, from: data)
    try expectEqual(decoded, event, "Codable JSON round-trip equality")
    try expectEqual(decoded.schemaVersion, "1.0", "schema_version == 1.0")
}

// MARK: - Runner Entrypoint

@main
enum CameraISPGuardTestRunner {
    static func main() {
        if CommandLine.arguments.contains("--emit-scenarios") {
            let names = [
                "builtin_nominal",
                "builtin_studio_light",
                "builtin_portrait_and_bg",
                "builtin_reactions_active",
                "external_logitech_brio",
                "continuity_iphone",
            ]
            var map: [String: ISPGuardStatusEvent] = [:]
            for name in names {
                map[name] = SyntheticScenarioFactory.evaluate(scenario: name)
            }
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.sortedKeys]
            do {
                let data = try encoder.encode(map)
                if let text = String(data: data, encoding: .utf8) {
                    print(text)
                    return
                }
            } catch {
                fputs("Failed to emit scenarios: \(error)\n", stderr)
                exit(1)
            }
            exit(1)
        }

        let tests: [(String, () throws -> Void)] = [
            ("T-S1 built-in nominal", testTS1_BuiltInNominal),
            ("T-S2 Center Stage restore on teardown", testTS2_CenterStageRestoreOnTeardown),
            ("T-S3 Studio Light active degraded", testTS3_StudioLightActiveDegraded),
            ("T-S4 combined effects + explicit prompt", testTS4_CombinedEffectsAndExplicitPrompt),
            ("T-S5 Reactions advisory vs active warning", testTS5_ReactionsAdvisoryVsActiveWarning),
            ("T-S6 CFR autoVideoFrameRate cleared before set", testTS6_CFRAutoVideoFrameRateClearedFirst),
            ("T-S7 CFR autoVideoFrameRate unsupported untouched", testTS7_CFRAutoVideoFrameRateUnsupportedNotWritten),
            ("T-S8 CFR macOS 26 locked input preference + invalid min guard", testTS8_CFRMacOS26LockedInputPreferenceAndGuard),
            ("T-S9 CFR unsupported target FPS fallback & strict", testTS9_CFRUnsupportedTargetFPSFallbackAndStrict),
            ("T-S10 CFR lockForConfiguration failure", testTS10_CFRLockForConfigurationFailure),
            ("T-S11 external UVC Logitech Brio contract", testTS11_ExternalUVCLogitechBrioContract),
            ("T-S12 Logitech C920 + generic UVC + Continuity rejection", testTS12_LogitechC920GenericUVCAndContinuityRejection),
            ("T-S13 settle-gated AVFoundation lock probe", testTS13_SettleGatedAVFoundationLockProbe),
            ("T-S14 strict JSON Codable round-trip", testTS14_StrictJSONRoundTrip),
        ]

        var passed = 0
        var failed = 0
        for (name, fn) in tests {
            do {
                try fn()
                passed += 1
                print("PASS: \(name)")
            } catch {
                failed += 1
                fputs("FAIL: \(name) -> \(error)\n", stderr)
            }
        }
        print("SUMMARY: \(passed)/\(tests.count) passed, \(failed) failed")
        if failed > 0 {
            exit(1)
        }
    }
}
