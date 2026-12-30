import Foundation

// MARK: - Minimal Deterministic Test Harness (Zero Camera Access)

private var totalTests = 0
private var passedTests = 0
private var failures: [String] = []

private func expect(_ condition: Bool, _ message: String, file: StaticString = #file, line: UInt = #line) {
    if !condition {
        failures.append("\(file):\(line): \(message)")
    }
}

private func expectNear(
    _ actual: Double,
    _ expected: Double,
    tol: Double = 1e-6,
    _ message: String,
    file: StaticString = #file,
    line: UInt = #line
) {
    if !actual.isFinite || abs(actual - expected) > tol {
        failures.append("\(file):\(line): \(message) (actual=\(actual), expected=\(expected), tol=\(tol))")
    }
}

private func runTest(_ name: String, _ body: () throws -> Void) {
    totalTests += 1
    let before = failures.count
    do {
        try body()
    } catch {
        failures.append("\(name): unexpected error \(error)")
    }
    if failures.count == before {
        passedTests += 1
        print("[PASS] \(name)")
    } else {
        print("[FAIL] \(name)")
        for msg in failures[before...] {
            print("       \(msg)")
        }
    }
}

// MARK: - Synthetic 76-Point Face Fixture Generator (Image-Space -> Vision Normalized)

/// Build a physically realistic synthetic 76-point `VisionFaceObservationData` in Vision normalized
/// bottom-left coordinates by constructing landmarks in face-local IOD units, applying arbitrary
/// center, IOD scale, and CCW roll angle, and packing into a Vision bounding box.
private func makeSyntheticFace(
    imageWidth: Int = 640,
    imageHeight: Int = 480,
    centerImg: Point2D = Point2D(x: 320.0, y: 240.0),
    iodPx: Double = 80.0,
    rollDeg: Double = 0.0,
    yawDeg: Double? = 0.0,
    pitchDeg: Double? = 0.0,
    mouthHeightIOD: Double = 0.08,
    mouthWidthIOD: Double = 0.62,
    browOffsetIOD: Double = -0.26,
    topHeadIOD: Double = -1.04,
    confidence: Double = 0.97,
    captureQuality: Double? = 0.88
) -> VisionFaceObservationData {
    // Positive rollDeg = CCW on screen -> u_x = (cos(-roll), sin(-roll)) in top-left image coords.
    let rad = -rollDeg * Double.pi / 180.0
    let ux = Point2D(x: cos(rad), y: sin(rad))
    let uy = Point2D(x: -ux.y, y: ux.x)

    func toImg(_ s: Double, _ t: Double) -> Point2D {
        Point2D(
            x: centerImg.x + (s * iodPx) * ux.x + (t * iodPx) * uy.x,
            y: centerImg.y + (s * iodPx) * ux.y + (t * iodPx) * uy.y
        )
    }

    let leftEyeImg = [
        toImg(-0.64, 0.00), toImg(-0.56, -0.07), toImg(-0.44, -0.07),
        toImg(-0.36, 0.00), toImg(-0.44, 0.07), toImg(-0.56, 0.07),
    ]
    let rightEyeImg = [
        toImg(0.36, 0.00), toImg(0.44, -0.07), toImg(0.56, -0.07),
        toImg(0.64, 0.00), toImg(0.56, 0.07), toImg(0.44, 0.07),
    ]
    let leftPupilImg = [toImg(-0.50, 0.00)]
    let rightPupilImg = [toImg(0.50, 0.00)]

    let leftBrowImg = [
        toImg(-0.72, browOffsetIOD + 0.04),
        toImg(-0.56, browOffsetIOD),
        toImg(-0.38, browOffsetIOD + 0.02),
        toImg(-0.24, browOffsetIOD + 0.05),
    ]
    let rightBrowImg = [
        toImg(0.24, browOffsetIOD + 0.05),
        toImg(0.38, browOffsetIOD + 0.02),
        toImg(0.56, browOffsetIOD),
        toImg(0.72, browOffsetIOD + 0.04),
    ]

    let noseCrestImg = [
        toImg(0.00, -0.04),
        toImg(0.00, 0.22),
        toImg(0.00, 0.48),
        toImg(0.00, 0.62),
    ]
    let noseImg = [
        toImg(-0.17, 0.56),
        toImg(-0.10, 0.65),
        toImg(0.00, 0.68),
        toImg(0.10, 0.65),
        toImg(0.17, 0.56),
    ]

    let halfMW = 0.5 * mouthWidthIOD
    let mouthCenterT = 0.96
    let halfInnerH = 0.5 * mouthHeightIOD
    let halfOuterH = halfInnerH + 0.06
    let outerLipsImg = [
        toImg(-halfMW, mouthCenterT),
        toImg(-0.20, mouthCenterT - halfOuterH),
        toImg(0.00, mouthCenterT - halfOuterH),
        toImg(0.20, mouthCenterT - halfOuterH),
        toImg(halfMW, mouthCenterT),
        toImg(0.20, mouthCenterT + halfOuterH),
        toImg(0.00, mouthCenterT + halfOuterH),
        toImg(-0.20, mouthCenterT + halfOuterH),
    ]
    let innerLipsImg = [
        toImg(-halfMW * 0.80, mouthCenterT),
        toImg(0.00, mouthCenterT - halfInnerH),
        toImg(halfMW * 0.80, mouthCenterT),
        toImg(0.00, mouthCenterT + halfInnerH),
    ]

    let contourImg = [
        toImg(-0.98, -0.05),
        toImg(-0.96, 0.25),
        toImg(-0.92, 0.55),
        toImg(-0.80, 0.90),
        toImg(-0.48, 1.24),
        toImg(0.00, 1.44),
        toImg(0.48, 1.24),
        toImg(0.80, 0.90),
        toImg(0.92, 0.55),
        toImg(0.96, 0.25),
        toImg(0.98, -0.05),
    ]

    // Bounding box spans contour + topHeadIOD along facial frame.
    let boxSamples = contourImg + [
        toImg(-0.98, topHeadIOD),
        toImg(0.00, topHeadIOD),
        toImg(0.98, topHeadIOD),
        toImg(0.00, 1.48),
    ]
    let minX = boxSamples.map(\.x).min()!
    let maxX = boxSamples.map(\.x).max()!
    let minY = boxSamples.map(\.y).min()!
    let maxY = boxSamples.map(\.y).max()!

    let w = Double(imageWidth)
    let h = Double(imageHeight)
    let visionBox = VisionRect(
        x: minX / w,
        y: 1.0 - (maxY / h),
        width: (maxX - minX) / w,
        height: (maxY - minY) / h
    )

    func toRelVision(_ pts: [Point2D]) -> [Point2D] {
        pts.map { p in
            let nx = p.x / w
            let nyBL = 1.0 - (p.y / h)
            return Point2D(
                x: (nx - visionBox.x) / visionBox.width,
                y: (nyBL - visionBox.y) / visionBox.height
            )
        }
    }

    let lm = FaceLandmarksInput(
        leftEye: toRelVision(leftEyeImg),
        rightEye: toRelVision(rightEyeImg),
        leftPupil: toRelVision(leftPupilImg),
        rightPupil: toRelVision(rightPupilImg),
        leftEyebrow: toRelVision(leftBrowImg),
        rightEyebrow: toRelVision(rightBrowImg),
        nose: toRelVision(noseImg),
        noseCrest: toRelVision(noseCrestImg),
        outerLips: toRelVision(outerLipsImg),
        innerLips: toRelVision(innerLipsImg),
        faceContour: toRelVision(contourImg)
    )

    return VisionFaceObservationData(
        boundingBox: visionBox,
        confidence: confidence,
        rollDeg: rollDeg,
        yawDeg: yawDeg,
        pitchDeg: pitchDeg,
        captureQuality: captureQuality,
        landmarks: lm
    )
}

private final class MockVisionProvider: VisionFrameProvider {
    var keyframeHandler: (FrameDescriptor) -> [VisionFaceObservationData] = { _ in [] }
    var trackHandler: (VisionRect, FrameDescriptor) -> VisionTrackingObservationData? = { _, _ in nil }
    var detectCalls = 0
    var trackCalls = 0
    var resetCalls = 0

    func detectFacesAndLandmarks(frame: FrameDescriptor) throws -> [VisionFaceObservationData] {
        detectCalls += 1
        return keyframeHandler(frame)
    }

    func trackObject(previousBox: VisionRect, frame: FrameDescriptor) throws -> VisionTrackingObservationData? {
        trackCalls += 1
        return trackHandler(previousBox, frame)
    }

    func resetSequenceHandler() {
        resetCalls += 1
    }
}

private func pointInRect(_ p: Point2D, _ r: PixelRect) -> Bool {
    p.x >= r.x - 1e-6 && p.x <= r.x2 + 1e-6 && p.y >= r.y - 1e-6 && p.y <= r.y2 + 1e-6
}

// MARK: - 18 Deterministic Offline Tests

@main
enum VisionROITestMain {
    static func main() {
runTest("01_vision_bottom_left_to_image_top_left_coordinate_flip") {
    let box = VisionRect(x: 0.25, y: 0.20, width: 0.30, height: 0.40)
    let rect = VisionROIGeometry.visionBoxToImageRect(box, imageWidth: 640, imageHeight: 480)
    expect(rect != nil, "rect must be non-nil")
    if let r = rect {
        expectNear(r.x, 160.0, "box x")
        expectNear(r.y, 192.0, "box y flipped from bottom-left")
        expectNear(r.width, 192.0, "box width")
        expectNear(r.height, 192.0, "box height")
    }
    let foreheadPt = VisionROIGeometry.visionLandmarkToImagePoint(
        Point2D(x: 0.5, y: 0.90), inBox: box, imageWidth: 640, imageHeight: 480
    )!
    let chinPt = VisionROIGeometry.visionLandmarkToImagePoint(
        Point2D(x: 0.5, y: 0.10), inBox: box, imageWidth: 640, imageHeight: 480
    )!
    expect(foreheadPt.y < chinPt.y, "forehead must have smaller y than chin in top-left coords")
    expectNear(foreheadPt.x, 256.0, "midline x")
    expectNear(foreheadPt.y, (1.0 - (0.20 + 0.90 * 0.40)) * 480.0, "forehead y")
}

runTest("02_canonical_frontal_roi_geometry_and_anatomy") {
    let face = makeSyntheticFace(centerImg: Point2D(x: 320, y: 240), iodPx: 80.0)
    let out = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [face]
    )
    expect(out.valid && out.status == "ok", "canonical frontal face must be valid")
    guard let fh = out.foreheadGlabella, let lc = out.leftCheek, let rc = out.rightCheek else {
        expect(false, "all three ROIs must be present")
        return
    }
    expect(fh.valid && lc.valid && rc.valid, "all three facial ROIs must be valid")
    expect(fh.boundingBox.y2 < 240.0 - 20.0, "forehead must sit safely above eye line")
    expect(lc.boundingBox.y > 240.0 + 24.0, "left cheek must sit safely below eye socket")
    expect(rc.boundingBox.y > 240.0 + 24.0, "right cheek must sit safely below eye socket")
    expect(lc.boundingBox.x2 < 320.0 - 20.0, "left cheek must clear left nostril")
    expect(rc.boundingBox.x > 320.0 + 20.0, "right cheek must clear right nostril")
    expect(lc.boundingBox.y2 < 240.0 + 68.0, "left cheek must clear upper lip")
    expectNear(lc.areaPx, rc.areaPx, tol: 1e-4, "frontal cheeks should be symmetric")
}

runTest("03_roll_rotation_invariance_ccw_and_cw") {
    let upright = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480,
        observations: [makeSyntheticFace(iodPx: 80.0, rollDeg: 0.0)]
    )
    let rolledCCW = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480,
        observations: [makeSyntheticFace(iodPx: 80.0, rollDeg: 20.0)]
    )
    let rolledCW = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480,
        observations: [makeSyntheticFace(iodPx: 80.0, rollDeg: -22.0)]
    )
    expect(upright.valid && rolledCCW.valid && rolledCW.valid, "all rolled faces must be valid")
    expectNear(rolledCCW.kinematics!.rollDeg, 20.0, tol: 1e-4, "CCW roll angle")
    expectNear(rolledCW.kinematics!.rollDeg, -22.0, tol: 1e-4, "CW roll angle")
    expectNear(rolledCCW.kinematics!.jawAperture, upright.kinematics!.jawAperture, tol: 1e-6, "jaw aperture CCW invariant")
    expectNear(rolledCW.kinematics!.jawAperture, upright.kinematics!.jawAperture, tol: 1e-6, "jaw aperture CW invariant")
    expectNear(rolledCCW.leftCheek!.areaPx, upright.leftCheek!.areaPx, tol: 1.0, "cheek area CCW invariant")
    expectNear(rolledCW.foreheadGlabella!.areaPx, upright.foreheadGlabella!.areaPx, tol: 1.0, "forehead area CW invariant")
}

runTest("04_glasses_top_and_bottom_rim_exclusion") {
    let iod = 84.0
    let cx = 320.0
    let cy = 240.0
    let face = makeSyntheticFace(centerImg: Point2D(x: cx, y: cy), iodPx: iod)
    let out = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [face]
    )
    expect(out.valid, "face with glasses geometry must be valid")
    // Realistic eyeglass frames: top rim up to -0.28*IOD, bottom rim down to +0.28*IOD, across [-0.85, +0.85]*IOD.
    let glassesZone = PixelRect(
        x: cx - 0.85 * iod,
        y: cy - 0.28 * iod,
        width: 1.70 * iod,
        height: 0.56 * iod
    )
    for roi in [out.foreheadGlabella!, out.leftCheek!, out.rightCheek!] {
        expect(!VisionROIGeometry.rectsOverlap(roi.boundingBox, glassesZone), "\(roi.name) must not overlap glasses zone")
        for v in roi.vertices {
            expect(!pointInRect(v, glassesZone), "\(roi.name) vertex inside glasses zone")
        }
    }
}

runTest("05_hairline_nostril_and_mouth_exclusion_with_tight_box") {
    // Tight upper box (topHeadIOD = -0.78) to verify hairline clipping still preserves forehead safely.
    let iod = 80.0
    let face = makeSyntheticFace(centerImg: Point2D(x: 320, y: 240), iodPx: iod, topHeadIOD: -0.78)
    let out = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [face]
    )
    expect(out.valid, "tight-forehead face must stay valid")
    let fh = out.foreheadGlabella!
    let pBox = out.primaryFaceBox!
    expect(fh.valid, "forehead must remain valid under tight hairline")
    expect(fh.boundingBox.y >= pBox.y + 0.14 * iod - 1e-4, "forehead must stay >= 0.14*IOD below face box top")
    // Mouth upper border sits near y = 240 + (0.96 - 0.10)*80 = 308.8; cheeks must stay >= 0.10*IOD above it.
    let mouthTopY = 240.0 + (0.96 - 0.10) * iod
    expect(out.leftCheek!.boundingBox.y2 <= mouthTopY - 0.10 * iod + 1e-4, "left cheek clears upper lip")
    expect(out.rightCheek!.boundingBox.y2 <= mouthTopY - 0.10 * iod + 1e-4, "right cheek clears upper lip")
}

runTest("06_extreme_yaw_fails_closed") {
    for yaw in [34.5, -38.0] {
        let face = makeSyntheticFace(yawDeg: yaw)
        let out = VisionROIGeometry.computeFrameOutput(
            timestamp: 2.0, imageWidth: 640, imageHeight: 480, observations: [face]
        )
        expect(!out.valid, "extreme yaw \(yaw) must fail closed")
        expect(out.status == "pose_out_of_range", "status must be pose_out_of_range")
        expect(out.foreheadGlabella == nil && out.leftCheek == nil && out.rightCheek == nil, "ROIs must be nil")
        expect(out.candidates.count == 1, "candidates still exported for PrimaryFaceLock")
    }
}

runTest("07_extreme_pitch_and_roll_fail_closed") {
    let highPitch = VisionROIGeometry.computeFrameOutput(
        timestamp: 2.0, imageWidth: 640, imageHeight: 480,
        observations: [makeSyntheticFace(pitchDeg: 28.0)]
    )
    let highRoll = VisionROIGeometry.computeFrameOutput(
        timestamp: 2.0, imageWidth: 640, imageHeight: 480,
        observations: [makeSyntheticFace(rollDeg: -42.0)]
    )
    expect(!highPitch.valid && highPitch.status == "pose_out_of_range", "extreme pitch fails closed")
    expect(!highRoll.valid && highRoll.status == "pose_out_of_range", "extreme roll fails closed")
}

runTest("08_multiface_deterministic_sorting") {
    let small = makeSyntheticFace(centerImg: Point2D(x: 100, y: 200), iodPx: 40.0, confidence: 0.99)
    let big = makeSyntheticFace(centerImg: Point2D(x: 360, y: 240), iodPx: 82.0, confidence: 0.91)
    let tieLeft = makeSyntheticFace(centerImg: Point2D(x: 180, y: 240), iodPx: 60.0, confidence: 0.95)
    let tieRight = makeSyntheticFace(centerImg: Point2D(x: 480, y: 240), iodPx: 60.0, confidence: 0.95)
    let tieLowConf = makeSyntheticFace(centerImg: Point2D(x: 120, y: 240), iodPx: 60.0, confidence: 0.80)

    let outA = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480,
        observations: [small, tieLowConf, tieRight, big, tieLeft]
    )
    let outB = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480,
        observations: [tieLeft, big, small, tieRight, tieLowConf]
    )
    expect(outA.candidates == outB.candidates, "candidate sort must be permutation-invariant")
    expect(outA.candidates.count == 5, "all 5 candidates preserved")
    expect(outA.candidates[0].areaPx > outA.candidates[1].areaPx, "largest face first")
    expect(outA.candidates[1].box.x < outA.candidates[2].box.x, "equal area+conf tie-broken by ascending x")
    expect(outA.candidates[2].confidence > outA.candidates[3].confidence, "equal area tie-broken by descending conf")
    expect(outA.candidates[4].areaPx < outA.candidates[3].areaPx, "smallest face last")
}

runTest("09_nan_and_infinity_guards") {
    let nanBox = VisionFaceObservationData(
        boundingBox: VisionRect(x: .nan, y: 0.2, width: 0.3, height: 0.3),
        confidence: 0.95
    )
    let infConf = VisionFaceObservationData(
        boundingBox: VisionRect(x: 0.2, y: 0.2, width: 0.3, height: 0.3),
        confidence: .infinity
    )
    var validWithNaNPoint = makeSyntheticFace()
    validWithNaNPoint.landmarks?.leftEye.append(Point2D(x: .nan, y: 0.5))
    validWithNaNPoint.landmarks?.nose.append(Point2D(x: 0.5, y: .infinity))

    let out = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480,
        observations: [nanBox, infConf, validWithNaNPoint]
    )
    expect(out.valid && out.candidates.count == 1, "bad boxes dropped, partial NaN landmarks sanitized")
    expect(out.kinematics!.jawAperture.isFinite, "jaw aperture must be finite")

    let badTime = VisionROIGeometry.computeFrameOutput(
        timestamp: .nan, imageWidth: 640, imageHeight: 480, observations: [validWithNaNPoint]
    )
    expect(!badTime.valid && badTime.status == "invalid_input", "NaN timestamp fails closed")
}

runTest("10_empty_and_missing_landmarks_fail_closed") {
    var noLandmarks = makeSyntheticFace()
    noLandmarks.landmarks = nil
    let outNil = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [noLandmarks]
    )
    expect(!outNil.valid && outNil.status == "insufficient_landmarks", "nil landmarks fail closed")

    var noEyes = makeSyntheticFace()
    noEyes.landmarks?.leftEye = []
    noEyes.landmarks?.leftPupil = []
    let outNoEyes = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [noEyes]
    )
    expect(!outNoEyes.valid && outNoEyes.status == "insufficient_landmarks", "missing eye fails closed")

    let tinyFace = makeSyntheticFace(iodPx: 5.0)
    let outTiny = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [tinyFace]
    )
    expect(!outTiny.valid && outTiny.status == "insufficient_landmarks", "sub-minimum IOD fails closed")
}

runTest("11_jaw_aperture_invariance_to_scale_and_translation") {
    let fSmall = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 1280, imageHeight: 720,
        observations: [makeSyntheticFace(imageWidth: 1280, imageHeight: 720, centerImg: Point2D(x: 420, y: 310), iodPx: 48.0, mouthHeightIOD: 0.14)]
    )
    let fMed = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 1280, imageHeight: 720,
        observations: [makeSyntheticFace(imageWidth: 1280, imageHeight: 720, centerImg: Point2D(x: 640, y: 360), iodPx: 96.0, mouthHeightIOD: 0.14)]
    )
    let fLarge = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 1280, imageHeight: 720,
        observations: [makeSyntheticFace(imageWidth: 1280, imageHeight: 720, centerImg: Point2D(x: 780, y: 390), iodPx: 144.0, mouthHeightIOD: 0.14)]
    )
    let k1 = fSmall.kinematics!, k2 = fMed.kinematics!, k3 = fLarge.kinematics!
    expectNear(k1.jawAperture, 0.14, tol: 1e-6, "small jaw_aperture")
    expectNear(k2.jawAperture, k1.jawAperture, tol: 1e-9, "medium jaw_aperture scale invariant")
    expectNear(k3.jawAperture, k1.jawAperture, tol: 1e-9, "large jaw_aperture scale invariant")
    expectNear(k3.mar, k1.mar, tol: 1e-9, "MAR scale invariant")
    expectNear(k3.lipStrain, k1.lipStrain, tol: 1e-9, "lip_strain scale invariant")
    expectNear(k3.browHeight, k1.browHeight, tol: 1e-9, "brow_height scale invariant")
    expectNear(k3.dJaw!, k1.dJaw!, tol: 1e-9, "d_jaw scale invariant")
}

runTest("12_jaw_aperture_tracks_speech_and_chewing_cleanly") {
    let closed = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480,
        observations: [makeSyntheticFace(mouthHeightIOD: 0.04)]
    )
    let speaking = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.1, imageWidth: 640, imageHeight: 480,
        observations: [makeSyntheticFace(mouthHeightIOD: 0.28)]
    )
    expectNear(closed.kinematics!.jawAperture, 0.04, tol: 1e-6, "closed jaw aperture")
    expectNear(speaking.kinematics!.jawAperture, 0.28, tol: 1e-6, "open jaw aperture")
    expect(speaking.kinematics!.jawAperture > closed.kinematics!.jawAperture * 5.0, "jaw aperture responds sharply")
    expectNear(speaking.kinematics!.browHeight, closed.kinematics!.browHeight, tol: 1e-6, "brow height unaffected by jaw")
}

runTest("13_background_strips_row_aligned_and_outside_face") {
    let face = makeSyntheticFace(centerImg: Point2D(x: 320, y: 240), iodPx: 80.0)
    let out = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [face]
    )
    let lbg = out.leftBackground!, rbg = out.rightBackground!, pBox = out.primaryFaceBox!
    expect(lbg.valid && rbg.valid, "both background strips must be valid on centered face")
    let roiMinY = min(out.foreheadGlabella!.boundingBox.y, min(out.leftCheek!.boundingBox.y, out.rightCheek!.boundingBox.y))
    let roiMaxY = max(out.foreheadGlabella!.boundingBox.y2, max(out.leftCheek!.boundingBox.y2, out.rightCheek!.boundingBox.y2))
    expectNear(lbg.rowStartPx, roiMinY, tol: 1e-6, "left_bg row start aligned to ROIs")
    expectNear(lbg.rowEndPx, roiMaxY, tol: 1e-6, "left_bg row end aligned to ROIs")
    expectNear(rbg.rowStartPx, roiMinY, tol: 1e-6, "right_bg row start aligned to ROIs")
    expectNear(rbg.rowEndPx, roiMaxY, tol: 1e-6, "right_bg row end aligned to ROIs")
    expect(!VisionROIGeometry.rectsOverlap(lbg.box, pBox), "left_bg must not overlap face")
    expect(!VisionROIGeometry.rectsOverlap(rbg.box, pBox), "right_bg must not overlap face")
    expect(lbg.box.x2 <= pBox.x - 16.0 + 1e-6, "left_bg clearance margin")
    expect(rbg.box.x >= pBox.x2 + 16.0 - 1e-6, "right_bg clearance margin")
}

runTest("14_background_strip_invalidated_when_bystander_overlaps") {
    let primary = makeSyntheticFace(centerImg: Point2D(x: 300, y: 240), iodPx: 80.0)
    // Bystander positioned right where right_bg falls (~x=440..500).
    let bystander = makeSyntheticFace(centerImg: Point2D(x: 470, y: 240), iodPx: 45.0)
    let out = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [primary, bystander]
    )
    expect(out.leftBackground!.valid, "left background clear of bystander")
    expect(!out.rightBackground!.valid, "right background overlapping bystander must fail closed")
    expectNear(out.rightBackground!.areaPx, 0.0, tol: 1e-9, "invalid strip reports 0 area")
}

runTest("15_keyframe_to_tracker_cadence_at_30hz") {
    let provider = MockVisionProvider()
    let baseFace = makeSyntheticFace(centerImg: Point2D(x: 320, y: 240), iodPx: 80.0)
    provider.keyframeHandler = { _ in [baseFace] }
    provider.trackHandler = { prev, _ in
        let shifted = VisionRect(x: prev.x + 0.001, y: prev.y, width: prev.width, height: prev.height)
        return VisionTrackingObservationData(boundingBox: shifted, confidence: 0.92)
    }

    let pipeline = VisionFaceROIPipeline(provider: provider, config: VisionROIConfig(keyframeIntervalSeconds: 0.25))
    var modes: [String] = []
    for i in 0..<20 {
        let out = try pipeline.process(frame: FrameDescriptor(timestamp: Double(i) / 30.0, width: 640, height: 480))
        expect(out.valid, "frame \(i) must be valid")
        modes.append(out.mode)
    }
    expect(modes[0] == "keyframe", "frame 0 is keyframe")
    expect(modes[1...7].allSatisfy { $0 == "tracked" }, "frames 1..7 tracked")
    expect(modes[8] == "keyframe", "frame 8 (0.2667s >= 0.25s) refreshes keyframe")
    expect(modes[9...15].allSatisfy { $0 == "tracked" }, "frames 9..15 tracked")
    expect(modes[16] == "keyframe", "frame 16 refreshes keyframe")
    expect(pipeline.keyframeCount == 3 && pipeline.trackedFrameCount == 17, "3 keyframes + 17 tracked frames")
    expect(pipeline.sequenceResetCount == 3 && provider.resetCalls == 3, "sequence handler reset once per keyframe")
}

runTest("16_tracker_low_confidence_triggers_immediate_keyframe_reset") {
    let provider = MockVisionProvider()
    let baseFace = makeSyntheticFace(centerImg: Point2D(x: 320, y: 240), iodPx: 80.0)
    provider.keyframeHandler = { _ in [baseFace] }
    provider.trackHandler = { prev, _ in
        VisionTrackingObservationData(boundingBox: prev, confidence: 0.22)
    }

    let pipeline = VisionFaceROIPipeline(provider: provider)
    let f0 = try pipeline.process(frame: FrameDescriptor(timestamp: 1.00, width: 640, height: 480))
    let f1 = try pipeline.process(frame: FrameDescriptor(timestamp: 1.033, width: 640, height: 480))
    expect(f0.mode == "keyframe", "initial frame keyframe")
    expect(f1.mode == "keyframe" && f1.sequenceReset, "low-confidence track immediately falls back to keyframe + reset")
    expect(pipeline.keyframeCount == 2 && pipeline.trackedFrameCount == 0, "no low-confidence track accepted")
    expect(provider.resetCalls == 2, "sequence handler reset on track drop")
}

runTest("17_timestamp_discontinuity_triggers_full_reset") {
    let provider = MockVisionProvider()
    let baseFace = makeSyntheticFace(centerImg: Point2D(x: 320, y: 240), iodPx: 80.0)
    provider.keyframeHandler = { _ in [baseFace] }
    provider.trackHandler = { prev, _ in VisionTrackingObservationData(boundingBox: prev, confidence: 0.95) }

    let pipeline = VisionFaceROIPipeline(provider: provider)
    _ = try pipeline.process(frame: FrameDescriptor(timestamp: 10.00, width: 640, height: 480))
    let f1 = try pipeline.process(frame: FrameDescriptor(timestamp: 10.033, width: 640, height: 480))
    let fGap = try pipeline.process(frame: FrameDescriptor(timestamp: 10.80, width: 640, height: 480))
    let fBack = try pipeline.process(frame: FrameDescriptor(timestamp: 10.75, width: 640, height: 480))

    expect(f1.mode == "tracked", "normal 30Hz step tracked")
    expect(fGap.mode == "keyframe" && fGap.sequenceReset, ">0.55s gap forces reset + keyframe")
    expect(fBack.mode == "keyframe" && fBack.sequenceReset, "non-monotonic clock forces reset + keyframe")
    expect(provider.resetCalls == 3, "three total sequence resets")
}

runTest("18_edge_clipping_near_image_border") {
    // Face pushed near top-left edge so left background disappears and forehead clips cleanly to y >= 0.
    let face = makeSyntheticFace(centerImg: Point2D(x: 90, y: 95), iodPx: 80.0)
    let out = VisionROIGeometry.computeFrameOutput(
        timestamp: 1.0, imageWidth: 640, imageHeight: 480, observations: [face]
    )
    expect(out.valid, "border face still yields valid ROIs")
    for roi in [out.foreheadGlabella, out.leftCheek, out.rightCheek].compactMap({ $0 }) where roi.valid {
        for v in roi.vertices {
            expect(v.x >= -1e-9 && v.x <= 640.0 + 1e-9 && v.y >= -1e-9 && v.y <= 480.0 + 1e-9,
                   "\(roi.name) vertex strictly within image bounds")
        }
    }
    expect(!out.leftBackground!.valid, "left background off-screen fails closed")
    expect(out.rightBackground!.valid, "right background remains valid")
}

// MARK: - Summary

print("Swift offline suite: \(passedTests)/\(totalTests) passed")
if !failures.isEmpty {
    exit(1)
}
    }
}
