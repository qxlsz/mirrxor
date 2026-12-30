import CoreGraphics
import CoreVideo
import Foundation
import ImageIO
import Vision

// MARK: - Core Geometry & Data Contracts

public struct Point2D: Codable, Equatable, Sendable {
    public var x: Double
    public var y: Double

    public init(x: Double, y: Double) {
        self.x = x
        self.y = y
    }

    public var isFinite: Bool {
        x.isFinite && y.isFinite
    }
}

/// Normalized bounding box in Apple Vision coordinates: [0, 1] x [0, 1], origin at bottom-left.
public struct VisionRect: Codable, Equatable, Sendable {
    public var x: Double
    public var y: Double
    public var width: Double
    public var height: Double

    public init(x: Double, y: Double, width: Double, height: Double) {
        self.x = x
        self.y = y
        self.width = width
        self.height = height
    }

    public var isValid: Bool {
        x.isFinite && y.isFinite && width.isFinite && height.isFinite && width > 0.0 && height > 0.0
    }

    public var cgRect: CGRect {
        CGRect(x: x, y: y, width: width, height: height)
    }

    public init(_ rect: CGRect) {
        self.x = Double(rect.origin.x)
        self.y = Double(rect.origin.y)
        self.width = Double(rect.size.width)
        self.height = Double(rect.size.height)
    }
}

/// Axis-aligned bounding box in top-left image pixel coordinates matching `mac_app/face_lock.py:Box`.
public struct PixelRect: Codable, Equatable, Sendable {
    public var x: Double
    public var y: Double
    public var width: Double
    public var height: Double

    public init(x: Double, y: Double, width: Double, height: Double) {
        self.x = x
        self.y = y
        self.width = width
        self.height = height
    }

    public var x2: Double { x + width }
    public var y2: Double { y + height }
    public var area: Double { max(0.0, width) * max(0.0, height) }

    public var isFiniteNonEmpty: Bool {
        x.isFinite && y.isFinite && width.isFinite && height.isFinite && width > 0.0 && height > 0.0
    }
}

/// 76-point facial landmark regions normalized to `face.boundingBox` (Apple Vision bottom-left origin).
public struct FaceLandmarksInput: Codable, Equatable, Sendable {
    public var leftEye: [Point2D]
    public var rightEye: [Point2D]
    public var leftPupil: [Point2D]
    public var rightPupil: [Point2D]
    public var leftEyebrow: [Point2D]
    public var rightEyebrow: [Point2D]
    public var nose: [Point2D]
    public var noseCrest: [Point2D]
    public var outerLips: [Point2D]
    public var innerLips: [Point2D]
    public var faceContour: [Point2D]

    public init(
        leftEye: [Point2D] = [],
        rightEye: [Point2D] = [],
        leftPupil: [Point2D] = [],
        rightPupil: [Point2D] = [],
        leftEyebrow: [Point2D] = [],
        rightEyebrow: [Point2D] = [],
        nose: [Point2D] = [],
        noseCrest: [Point2D] = [],
        outerLips: [Point2D] = [],
        innerLips: [Point2D] = [],
        faceContour: [Point2D] = []
    ) {
        self.leftEye = leftEye
        self.rightEye = rightEye
        self.leftPupil = leftPupil
        self.rightPupil = rightPupil
        self.leftEyebrow = leftEyebrow
        self.rightEyebrow = rightEyebrow
        self.nose = nose
        self.noseCrest = noseCrest
        self.outerLips = outerLips
        self.innerLips = innerLips
        self.faceContour = faceContour
    }

    enum CodingKeys: String, CodingKey {
        case leftEye = "left_eye"
        case rightEye = "right_eye"
        case leftPupil = "left_pupil"
        case rightPupil = "right_pupil"
        case leftEyebrow = "left_eyebrow"
        case rightEyebrow = "right_eyebrow"
        case nose
        case noseCrest = "nose_crest"
        case outerLips = "outer_lips"
        case innerLips = "inner_lips"
        case faceContour = "face_contour"
    }
}

/// Pure Swift representation of a `VNFaceObservation` decoupled from Vision runtime objects.
public struct VisionFaceObservationData: Codable, Equatable, Sendable {
    public var boundingBox: VisionRect
    public var confidence: Double
    public var rollDeg: Double?
    public var yawDeg: Double?
    public var pitchDeg: Double?
    public var captureQuality: Double?
    public var landmarks: FaceLandmarksInput?

    public init(
        boundingBox: VisionRect,
        confidence: Double = 0.95,
        rollDeg: Double? = nil,
        yawDeg: Double? = nil,
        pitchDeg: Double? = nil,
        captureQuality: Double? = nil,
        landmarks: FaceLandmarksInput? = nil
    ) {
        self.boundingBox = boundingBox
        self.confidence = confidence
        self.rollDeg = rollDeg
        self.yawDeg = yawDeg
        self.pitchDeg = pitchDeg
        self.captureQuality = captureQuality
        self.landmarks = landmarks
    }

    enum CodingKeys: String, CodingKey {
        case boundingBox = "bounding_box"
        case confidence
        case rollDeg = "roll_deg"
        case yawDeg = "yaw_deg"
        case pitchDeg = "pitch_deg"
        case captureQuality = "capture_quality"
        case landmarks
    }
}

public struct VisionTrackingObservationData: Codable, Equatable, Sendable {
    public var boundingBox: VisionRect
    public var confidence: Double

    public init(boundingBox: VisionRect, confidence: Double) {
        self.boundingBox = boundingBox
        self.confidence = confidence
    }

    enum CodingKeys: String, CodingKey {
        case boundingBox = "bounding_box"
        case confidence
    }
}

public struct FrameDescriptor {
    public var timestamp: Double
    public var width: Int
    public var height: Int
    public var orientation: CGImagePropertyOrientation
    public var pixelBuffer: CVPixelBuffer?

    public init(
        timestamp: Double,
        width: Int,
        height: Int,
        orientation: CGImagePropertyOrientation = .up,
        pixelBuffer: CVPixelBuffer? = nil
    ) {
        self.timestamp = timestamp
        self.width = width
        self.height = height
        self.orientation = orientation
        self.pixelBuffer = pixelBuffer
    }
}

public struct ROIPolygon: Codable, Equatable, Sendable {
    public var name: String
    public var valid: Bool
    public var vertices: [Point2D]
    public var boundingBox: PixelRect
    public var areaPx: Double

    public init(
        name: String,
        valid: Bool,
        vertices: [Point2D],
        boundingBox: PixelRect,
        areaPx: Double
    ) {
        self.name = name
        self.valid = valid
        self.vertices = vertices
        self.boundingBox = boundingBox
        self.areaPx = areaPx
    }

    enum CodingKeys: String, CodingKey {
        case name
        case valid
        case vertices
        case boundingBox = "bounding_box"
        case areaPx = "area_px"
    }
}

public struct BackgroundStrip: Codable, Equatable, Sendable {
    public var name: String
    public var valid: Bool
    public var box: PixelRect
    public var rowStartPx: Double
    public var rowEndPx: Double
    public var areaPx: Double

    public init(
        name: String,
        valid: Bool,
        box: PixelRect,
        rowStartPx: Double,
        rowEndPx: Double,
        areaPx: Double
    ) {
        self.name = name
        self.valid = valid
        self.box = box
        self.rowStartPx = rowStartPx
        self.rowEndPx = rowEndPx
        self.areaPx = areaPx
    }

    enum CodingKeys: String, CodingKey {
        case name
        case valid
        case box
        case rowStartPx = "row_start_px"
        case rowEndPx = "row_end_px"
        case areaPx = "area_px"
    }
}

public struct JawKinematics: Codable, Equatable, Sendable {
    /// Microphone-free jaw aperture scalar: mouth_height / interocular_distance (scale & roll invariant).
    public var jawAperture: Double
    /// Mouth aspect ratio: mouth_height / mouth_width.
    public var mar: Double
    /// AU12 lip strain proxy: mouth_width / interocular_distance.
    public var lipStrain: Double
    /// Chin-to-nasion distance normalized by interocular distance (for jaw_veto).
    public var dJaw: Double?
    /// Eyebrow-to-eye vertical elevation normalized by interocular distance (AU1/AU2/AU4).
    public var browHeight: Double
    public var interocularDistancePx: Double
    public var rollDeg: Double
    public var yawDeg: Double
    public var pitchDeg: Double

    public init(
        jawAperture: Double,
        mar: Double,
        lipStrain: Double,
        dJaw: Double?,
        browHeight: Double,
        interocularDistancePx: Double,
        rollDeg: Double,
        yawDeg: Double,
        pitchDeg: Double
    ) {
        self.jawAperture = jawAperture
        self.mar = mar
        self.lipStrain = lipStrain
        self.dJaw = dJaw
        self.browHeight = browHeight
        self.interocularDistancePx = interocularDistancePx
        self.rollDeg = rollDeg
        self.yawDeg = yawDeg
        self.pitchDeg = pitchDeg
    }

    enum CodingKeys: String, CodingKey {
        case jawAperture = "jaw_aperture"
        case mar
        case lipStrain = "lip_strain"
        case dJaw = "d_jaw"
        case browHeight = "brow_height"
        case interocularDistancePx = "interocular_distance_px"
        case rollDeg = "roll_deg"
        case yawDeg = "yaw_deg"
        case pitchDeg = "pitch_deg"
    }
}

/// Multi-face candidate formatted for `mac_app/face_lock.py:PrimaryFaceLock` (`56220c1`).
public struct FaceCandidate: Codable, Equatable, Sendable {
    public var box: PixelRect
    public var confidence: Double
    public var yawDeg: Double
    public var pitchDeg: Double
    public var rollDeg: Double
    public var captureQuality: Double?
    public var areaPx: Double

    public init(
        box: PixelRect,
        confidence: Double,
        yawDeg: Double,
        pitchDeg: Double,
        rollDeg: Double,
        captureQuality: Double?,
        areaPx: Double
    ) {
        self.box = box
        self.confidence = confidence
        self.yawDeg = yawDeg
        self.pitchDeg = pitchDeg
        self.rollDeg = rollDeg
        self.captureQuality = captureQuality
        self.areaPx = areaPx
    }

    enum CodingKeys: String, CodingKey {
        case box
        case confidence
        case yawDeg = "yaw_deg"
        case pitchDeg = "pitch_deg"
        case rollDeg = "roll_deg"
        case captureQuality = "capture_quality"
        case areaPx = "area_px"
    }
}

public struct VisionROIConfig: Codable, Equatable, Sendable {
    public var keyframeIntervalSeconds: Double
    public var maxTrackedFramesWithoutKeyframe: Int
    public var maxFrameGapSeconds: Double
    public var minTrackingConfidence: Double
    public var boxSmoothAlpha: Double
    public var maxYawDeg: Double
    public var maxPitchDeg: Double
    public var maxRollDeg: Double
    public var minIODPx: Double
    public var minROIAreaPx: Double

    public init(
        keyframeIntervalSeconds: Double = 0.25,
        maxTrackedFramesWithoutKeyframe: Int = 8,
        maxFrameGapSeconds: Double = 0.55,
        minTrackingConfidence: Double = 0.40,
        boxSmoothAlpha: Double = 0.35,
        maxYawDeg: Double = 30.0,
        maxPitchDeg: Double = 25.0,
        maxRollDeg: Double = 35.0,
        minIODPx: Double = 8.0,
        minROIAreaPx: Double = 24.0
    ) {
        self.keyframeIntervalSeconds = keyframeIntervalSeconds
        self.maxTrackedFramesWithoutKeyframe = maxTrackedFramesWithoutKeyframe
        self.maxFrameGapSeconds = maxFrameGapSeconds
        self.minTrackingConfidence = minTrackingConfidence
        self.boxSmoothAlpha = boxSmoothAlpha
        self.maxYawDeg = maxYawDeg
        self.maxPitchDeg = maxPitchDeg
        self.maxRollDeg = maxRollDeg
        self.minIODPx = minIODPx
        self.minROIAreaPx = minROIAreaPx
    }

    enum CodingKeys: String, CodingKey {
        case keyframeIntervalSeconds = "keyframe_interval_seconds"
        case maxTrackedFramesWithoutKeyframe = "max_tracked_frames_without_keyframe"
        case maxFrameGapSeconds = "max_frame_gap_seconds"
        case minTrackingConfidence = "min_tracking_confidence"
        case boxSmoothAlpha = "box_smooth_alpha"
        case maxYawDeg = "max_yaw_deg"
        case maxPitchDeg = "max_pitch_deg"
        case maxRollDeg = "max_roll_deg"
        case minIODPx = "min_iod_px"
        case minROIAreaPx = "min_roi_area_px"
    }
}

public struct VisionROIFrameOutput: Codable, Equatable, Sendable {
    public var timestamp: Double
    public var imageWidth: Int
    public var imageHeight: Int
    public var mode: String
    public var status: String
    public var valid: Bool
    public var trackingConfidence: Double
    public var sequenceReset: Bool
    public var primaryFaceBox: PixelRect?
    public var candidates: [FaceCandidate]
    public var foreheadGlabella: ROIPolygon?
    public var leftCheek: ROIPolygon?
    public var rightCheek: ROIPolygon?
    public var leftBackground: BackgroundStrip?
    public var rightBackground: BackgroundStrip?
    public var kinematics: JawKinematics?

    public init(
        timestamp: Double,
        imageWidth: Int,
        imageHeight: Int,
        mode: String,
        status: String,
        valid: Bool,
        trackingConfidence: Double,
        sequenceReset: Bool,
        primaryFaceBox: PixelRect?,
        candidates: [FaceCandidate],
        foreheadGlabella: ROIPolygon?,
        leftCheek: ROIPolygon?,
        rightCheek: ROIPolygon?,
        leftBackground: BackgroundStrip?,
        rightBackground: BackgroundStrip?,
        kinematics: JawKinematics?
    ) {
        self.timestamp = timestamp
        self.imageWidth = imageWidth
        self.imageHeight = imageHeight
        self.mode = mode
        self.status = status
        self.valid = valid
        self.trackingConfidence = trackingConfidence
        self.sequenceReset = sequenceReset
        self.primaryFaceBox = primaryFaceBox
        self.candidates = candidates
        self.foreheadGlabella = foreheadGlabella
        self.leftCheek = leftCheek
        self.rightCheek = rightCheek
        self.leftBackground = leftBackground
        self.rightBackground = rightBackground
        self.kinematics = kinematics
    }

    enum CodingKeys: String, CodingKey {
        case timestamp
        case imageWidth = "image_width"
        case imageHeight = "image_height"
        case mode
        case status
        case valid
        case trackingConfidence = "tracking_confidence"
        case sequenceReset = "sequence_reset"
        case primaryFaceBox = "primary_face_box"
        case candidates
        case foreheadGlabella = "forehead_glabella"
        case leftCheek = "left_cheek"
        case rightCheek = "right_cheek"
        case leftBackground = "left_background"
        case rightBackground = "right_background"
        case kinematics
    }
}

// MARK: - Pure Deterministic Geometry Engine

public enum VisionROIGeometry {
    /// Convert Apple Vision normalized bottom-left bounding box into clipped top-left pixel coordinates.
    public static func visionBoxToImageRect(
        _ box: VisionRect,
        imageWidth: Int,
        imageHeight: Int
    ) -> PixelRect? {
        guard imageWidth > 0, imageHeight > 0, box.isValid else { return nil }
        let w = Double(imageWidth)
        let h = Double(imageHeight)
        let rawX1 = box.x * w
        let rawX2 = (box.x + box.width) * w
        let rawY1 = (1.0 - (box.y + box.height)) * h
        let rawY2 = (1.0 - box.y) * h

        let x1 = min(max(rawX1, 0.0), w)
        let x2 = min(max(rawX2, 0.0), w)
        let y1 = min(max(rawY1, 0.0), h)
        let y2 = min(max(rawY2, 0.0), h)
        let cw = x2 - x1
        let ch = y2 - y1
        guard cw.isFinite, ch.isFinite, cw > 0.0, ch > 0.0 else { return nil }
        return PixelRect(x: x1, y: y1, width: cw, height: ch)
    }

    /// Convert a Vision normalized landmark point (relative to `boundingBox`, bottom-left origin)
    /// into top-left image pixel coordinates.
    public static func visionLandmarkToImagePoint(
        _ pt: Point2D,
        inBox box: VisionRect,
        imageWidth: Int,
        imageHeight: Int
    ) -> Point2D? {
        guard imageWidth > 0, imageHeight > 0, box.isValid, pt.isFinite else { return nil }
        let nx = box.x + pt.x * box.width
        let nyBottomLeft = box.y + pt.y * box.height
        let ix = nx * Double(imageWidth)
        let iy = (1.0 - nyBottomLeft) * Double(imageHeight)
        guard ix.isFinite, iy.isFinite else { return nil }
        return Point2D(x: ix, y: iy)
    }

    /// Sutherland-Hodgman polygon clipping against `[0, width] x [0, height]`.
    public static func clipPolygonToImage(
        _ polygon: [Point2D],
        width: Double,
        height: Double
    ) -> [Point2D] {
        guard width > 0.0, height > 0.0, polygon.count >= 3 else { return [] }

        func clip(
            _ pts: [Point2D],
            inside: (Point2D) -> Bool,
            intersect: (Point2D, Point2D) -> Point2D
        ) -> [Point2D] {
            guard !pts.isEmpty else { return [] }
            var output: [Point2D] = []
            output.reserveCapacity(pts.count + 2)
            var prev = pts[pts.count - 1]
            var prevIn = inside(prev)
            for curr in pts {
                let currIn = inside(curr)
                if currIn {
                    if !prevIn {
                        output.append(intersect(prev, curr))
                    }
                    output.append(curr)
                } else if prevIn {
                    output.append(intersect(prev, curr))
                }
                prev = curr
                prevIn = currIn
            }
            return output
        }

        var poly = polygon
        // Left: x >= 0
        poly = clip(poly, inside: { $0.x >= 0.0 }) { a, b in
            let dx = b.x - a.x
            let t = abs(dx) > 1e-12 ? (0.0 - a.x) / dx : 0.0
            return Point2D(x: 0.0, y: a.y + t * (b.y - a.y))
        }
        // Right: x <= width
        poly = clip(poly, inside: { $0.x <= width }) { a, b in
            let dx = b.x - a.x
            let t = abs(dx) > 1e-12 ? (width - a.x) / dx : 0.0
            return Point2D(x: width, y: a.y + t * (b.y - a.y))
        }
        // Top: y >= 0
        poly = clip(poly, inside: { $0.y >= 0.0 }) { a, b in
            let dy = b.y - a.y
            let t = abs(dy) > 1e-12 ? (0.0 - a.y) / dy : 0.0
            return Point2D(x: a.x + t * (b.x - a.x), y: 0.0)
        }
        // Bottom: y <= height
        poly = clip(poly, inside: { $0.y <= height }) { a, b in
            let dy = b.y - a.y
            let t = abs(dy) > 1e-12 ? (height - a.y) / dy : 0.0
            return Point2D(x: a.x + t * (b.x - a.x), y: height)
        }
        return poly
    }

    public static func polygonArea(_ polygon: [Point2D]) -> Double {
        guard polygon.count >= 3 else { return 0.0 }
        var sum = 0.0
        for i in 0..<polygon.count {
            let a = polygon[i]
            let b = polygon[(i + 1) % polygon.count]
            sum += a.x * b.y - b.x * a.y
        }
        return 0.5 * abs(sum)
    }

    public static func polygonBoundingBox(_ polygon: [Point2D]) -> PixelRect {
        guard let first = polygon.first else {
            return PixelRect(x: 0.0, y: 0.0, width: 0.0, height: 0.0)
        }
        var minX = first.x
        var maxX = first.x
        var minY = first.y
        var maxY = first.y
        for p in polygon.dropFirst() {
            if p.x < minX { minX = p.x }
            if p.x > maxX { maxX = p.x }
            if p.y < minY { minY = p.y }
            if p.y > maxY { maxY = p.y }
        }
        return PixelRect(x: minX, y: minY, width: max(0.0, maxX - minX), height: max(0.0, maxY - minY))
    }

    public static func rectsOverlap(_ a: PixelRect, _ b: PixelRect) -> Bool {
        let ix1 = max(a.x, b.x)
        let iy1 = max(a.y, b.y)
        let ix2 = min(a.x2, b.x2)
        let iy2 = min(a.y2, b.y2)
        return (ix2 - ix1) > 1e-9 && (iy2 - iy1) > 1e-9
    }

    private static func sanitizeAngle(_ angle: Double?) -> Double? {
        guard let a = angle, a.isFinite else { return nil }
        return a
    }

    private static func sanitizeConfidence(_ c: Double) -> Double? {
        guard c.isFinite else { return nil }
        return min(max(c, 0.0), 1.0)
    }

    private static func sanitizeQuality(_ q: Double?) -> Double? {
        guard let val = q, val.isFinite else { return nil }
        return min(max(val, 0.0), 1.0)
    }

    private static func convertRegion(
        _ points: [Point2D],
        inBox box: VisionRect,
        imageWidth: Int,
        imageHeight: Int
    ) -> [Point2D] {
        var out: [Point2D] = []
        out.reserveCapacity(points.count)
        for p in points {
            if let imgPt = visionLandmarkToImagePoint(
                p,
                inBox: box,
                imageWidth: imageWidth,
                imageHeight: imageHeight
            ) {
                out.append(imgPt)
            }
        }
        return out
    }

    private static func centroid(_ points: [Point2D]) -> Point2D? {
        guard !points.isEmpty else { return nil }
        var sx = 0.0
        var sy = 0.0
        for p in points {
            sx += p.x
            sy += p.y
        }
        let inv = 1.0 / Double(points.count)
        return Point2D(x: sx * inv, y: sy * inv)
    }

    /// Deterministically sort valid face candidates: descending area, descending confidence,
    /// ascending box.x, ascending box.y.
    public static func buildSortedCandidates(
        _ observations: [VisionFaceObservationData],
        imageWidth: Int,
        imageHeight: Int
    ) -> [(candidate: FaceCandidate, observation: VisionFaceObservationData)] {
        var pairs: [(candidate: FaceCandidate, observation: VisionFaceObservationData)] = []
        pairs.reserveCapacity(observations.count)
        for obs in observations {
            guard let rect = visionBoxToImageRect(obs.boundingBox, imageWidth: imageWidth, imageHeight: imageHeight),
                  let conf = sanitizeConfidence(obs.confidence)
            else { continue }
            let yaw = sanitizeAngle(obs.yawDeg) ?? 0.0
            let pitch = sanitizeAngle(obs.pitchDeg) ?? 0.0
            let roll = sanitizeAngle(obs.rollDeg) ?? 0.0
            let quality = sanitizeQuality(obs.captureQuality)
            let cand = FaceCandidate(
                box: rect,
                confidence: conf,
                yawDeg: yaw,
                pitchDeg: pitch,
                rollDeg: roll,
                captureQuality: quality,
                areaPx: rect.area
            )
            pairs.append((cand, obs))
        }
        pairs.sort { lhs, rhs in
            let a = lhs.candidate
            let b = rhs.candidate
            if abs(a.areaPx - b.areaPx) > 1e-9 { return a.areaPx > b.areaPx }
            if abs(a.confidence - b.confidence) > 1e-9 { return a.confidence > b.confidence }
            if abs(a.box.x - b.box.x) > 1e-9 { return a.box.x < b.box.x }
            return a.box.y < b.box.y
        }
        return pairs
    }

    /// Build row-aligned left/right non-skin background strips matching the facial ROI vertical span.
    public static func buildBackgroundStrips(
        primaryBox: PixelRect,
        allCandidateBoxes: [PixelRect],
        roiBoxes: [PixelRect],
        imageWidth: Int,
        imageHeight: Int
    ) -> (left: BackgroundStrip, right: BackgroundStrip) {
        let w = Double(imageWidth)
        let h = Double(imageHeight)

        let yStart: Double
        let yEnd: Double
        if !roiBoxes.isEmpty {
            let minY = roiBoxes.map(\.y).min() ?? primaryBox.y
            let maxY = roiBoxes.map(\.y2).max() ?? primaryBox.y2
            yStart = min(max(minY, 0.0), h)
            yEnd = min(max(maxY, 0.0), h)
        } else {
            yStart = min(max(primaryBox.y + 0.13 * primaryBox.height, 0.0), h)
            yEnd = min(max(primaryBox.y + 0.72 * primaryBox.height, 0.0), h)
        }
        let stripH = max(0.0, yEnd - yStart)
        let marginX = max(0.18 * primaryBox.width, 16.0)
        let targetW = min(max(0.22 * primaryBox.width, 20.0), 0.18 * w)

        func makeStrip(name: String, rawX1: Double, rawX2: Double) -> BackgroundStrip {
            let x1 = min(max(rawX1, 0.0), w)
            let x2 = min(max(rawX2, 0.0), w)
            let cw = max(0.0, x2 - x1)
            let box = PixelRect(x: x1, y: yStart, width: cw, height: stripH)
            var isValid = cw >= 12.0 && stripH >= 16.0
            if isValid {
                for faceBox in allCandidateBoxes {
                    if rectsOverlap(box, faceBox) {
                        isValid = false
                        break
                    }
                }
            }
            return BackgroundStrip(
                name: name,
                valid: isValid,
                box: box,
                rowStartPx: yStart,
                rowEndPx: yEnd,
                areaPx: isValid ? box.area : 0.0
            )
        }

        let leftStrip = makeStrip(
            name: "left_bg",
            rawX1: primaryBox.x - marginX - targetW,
            rawX2: primaryBox.x - marginX
        )
        let rightStrip = makeStrip(
            name: "right_bg",
            rawX1: primaryBox.x2 + marginX,
            rawX2: primaryBox.x2 + marginX + targetW
        )
        return (leftStrip, rightStrip)
    }

    private static func makeOrientedROI(
        name: String,
        sMin: Double,
        sMax: Double,
        tMin: Double,
        tMax: Double,
        minSpanS: Double,
        minSpanT: Double,
        minAreaPx: Double,
        eMid: Point2D,
        ux: Point2D,
        uy: Point2D,
        iod: Double,
        imageWidth: Double,
        imageHeight: Double
    ) -> ROIPolygon {
        let spanS = sMax - sMin
        let spanT = tMax - tMin
        guard spanS.isFinite, spanT.isFinite, spanS >= minSpanS, spanT >= minSpanT else {
            return ROIPolygon(
                name: name,
                valid: false,
                vertices: [],
                boundingBox: PixelRect(x: 0.0, y: 0.0, width: 0.0, height: 0.0),
                areaPx: 0.0
            )
        }

        func toImage(_ s: Double, _ t: Double) -> Point2D {
            Point2D(
                x: eMid.x + (s * iod) * ux.x + (t * iod) * uy.x,
                y: eMid.y + (s * iod) * ux.y + (t * iod) * uy.y
            )
        }

        let rawPoly = [
            toImage(sMin, tMin),
            toImage(sMax, tMin),
            toImage(sMax, tMax),
            toImage(sMin, tMax),
        ]
        let clipped = clipPolygonToImage(rawPoly, width: imageWidth, height: imageHeight)
        let area = polygonArea(clipped)
        let bbox = polygonBoundingBox(clipped)
        let valid = clipped.count >= 3 && area >= minAreaPx
        return ROIPolygon(
            name: name,
            valid: valid,
            vertices: valid ? clipped : [],
            boundingBox: valid ? bbox : PixelRect(x: 0.0, y: 0.0, width: 0.0, height: 0.0),
            areaPx: valid ? area : 0.0
        )
    }

    /// Evaluate a single frame's face observations into deterministic rPPG ROIs, jaw kinematics,
    /// row-aligned background strips, and sorted `PrimaryFaceLock` candidates.
    public static func computeFrameOutput(
        timestamp: Double,
        imageWidth: Int,
        imageHeight: Int,
        mode: String = "keyframe",
        trackingConfidence: Double = 1.0,
        sequenceReset: Bool = false,
        observations: [VisionFaceObservationData],
        config: VisionROIConfig = VisionROIConfig()
    ) -> VisionROIFrameOutput {
        let safeTimestamp = timestamp.isFinite ? timestamp : 0.0
        let safeTrackConf = sanitizeConfidence(trackingConfidence) ?? 0.0

        guard timestamp.isFinite, imageWidth > 0, imageHeight > 0 else {
            return VisionROIFrameOutput(
                timestamp: safeTimestamp,
                imageWidth: max(0, imageWidth),
                imageHeight: max(0, imageHeight),
                mode: mode,
                status: "invalid_input",
                valid: false,
                trackingConfidence: safeTrackConf,
                sequenceReset: sequenceReset,
                primaryFaceBox: nil,
                candidates: [],
                foreheadGlabella: nil,
                leftCheek: nil,
                rightCheek: nil,
                leftBackground: nil,
                rightBackground: nil,
                kinematics: nil
            )
        }

        let sortedPairs = buildSortedCandidates(observations, imageWidth: imageWidth, imageHeight: imageHeight)
        let candidates = sortedPairs.map(\.candidate)
        let allCandidateBoxes = candidates.map(\.box)

        guard let primaryPair = sortedPairs.first else {
            return VisionROIFrameOutput(
                timestamp: safeTimestamp,
                imageWidth: imageWidth,
                imageHeight: imageHeight,
                mode: mode,
                status: "no_face",
                valid: false,
                trackingConfidence: safeTrackConf,
                sequenceReset: sequenceReset,
                primaryFaceBox: nil,
                candidates: [],
                foreheadGlabella: nil,
                leftCheek: nil,
                rightCheek: nil,
                leftBackground: nil,
                rightBackground: nil,
                kinematics: nil
            )
        }

        let primaryCand = primaryPair.candidate
        let primaryObs = primaryPair.observation
        let primaryBox = primaryCand.box

        // Fail closed on extreme yaw/pitch/roll from Vision observation metadata.
        let obsYawDeg = sanitizeAngle(primaryObs.yawDeg) ?? 0.0
        let obsPitchDeg = sanitizeAngle(primaryObs.pitchDeg) ?? 0.0
        let obsRollDeg = sanitizeAngle(primaryObs.rollDeg)

        func failClosed(status: String, kinematics: JawKinematics? = nil) -> VisionROIFrameOutput {
            let bg = buildBackgroundStrips(
                primaryBox: primaryBox,
                allCandidateBoxes: allCandidateBoxes,
                roiBoxes: [],
                imageWidth: imageWidth,
                imageHeight: imageHeight
            )
            return VisionROIFrameOutput(
                timestamp: safeTimestamp,
                imageWidth: imageWidth,
                imageHeight: imageHeight,
                mode: mode,
                status: status,
                valid: false,
                trackingConfidence: safeTrackConf,
                sequenceReset: sequenceReset,
                primaryFaceBox: primaryBox,
                candidates: candidates,
                foreheadGlabella: nil,
                leftCheek: nil,
                rightCheek: nil,
                leftBackground: bg.left,
                rightBackground: bg.right,
                kinematics: kinematics
            )
        }

        if abs(obsYawDeg) > config.maxYawDeg
            || abs(obsPitchDeg) > config.maxPitchDeg
            || (obsRollDeg != nil && abs(obsRollDeg!) > config.maxRollDeg)
        {
            return failClosed(status: "pose_out_of_range")
        }

        guard let lm = primaryObs.landmarks else {
            return failClosed(status: "insufficient_landmarks")
        }

        let box = primaryObs.boundingBox
        let leftEyePts = convertRegion(lm.leftEye, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let rightEyePts = convertRegion(lm.rightEye, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let leftPupilPts = convertRegion(lm.leftPupil, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let rightPupilPts = convertRegion(lm.rightPupil, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let leftBrowPts = convertRegion(lm.leftEyebrow, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let rightBrowPts = convertRegion(lm.rightEyebrow, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let nosePts = convertRegion(lm.nose, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let noseCrestPts = convertRegion(lm.noseCrest, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let outerLipsPts = convertRegion(lm.outerLips, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let innerLipsPts = convertRegion(lm.innerLips, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)
        let contourPts = convertRegion(lm.faceContour, inBox: box, imageWidth: imageWidth, imageHeight: imageHeight)

        let allEyes = leftEyePts + rightEyePts
        let allBrows = leftBrowPts + rightBrowPts
        let noseCombined = nosePts.isEmpty ? noseCrestPts : nosePts
        let mouthForAperture = innerLipsPts.isEmpty ? outerLipsPts : innerLipsPts
        let mouthForWidth = outerLipsPts.isEmpty ? innerLipsPts : outerLipsPts

        guard let eyeAnchorA = centroid(leftPupilPts.isEmpty ? leftEyePts : leftPupilPts),
              let eyeAnchorB = centroid(rightPupilPts.isEmpty ? rightEyePts : rightPupilPts),
              !allEyes.isEmpty,
              !allBrows.isEmpty,
              !noseCombined.isEmpty,
              !mouthForAperture.isEmpty,
              !mouthForWidth.isEmpty
        else {
            return failClosed(status: "insufficient_landmarks")
        }

        // Order viewer-left eye and viewer-right eye deterministically in image space.
        let eLeft: Point2D
        let eRight: Point2D
        if eyeAnchorA.x <= eyeAnchorB.x {
            eLeft = eyeAnchorA
            eRight = eyeAnchorB
        } else {
            eLeft = eyeAnchorB
            eRight = eyeAnchorA
        }

        let vx = eRight.x - eLeft.x
        let vy = eRight.y - eLeft.y
        let iod = hypot(vx, vy)
        guard iod.isFinite, iod >= max(config.minIODPx, 0.12 * primaryBox.width) else {
            return failClosed(status: "insufficient_landmarks")
        }

        let ux = Point2D(x: vx / iod, y: vy / iod)
        let uy = Point2D(x: -ux.y, y: ux.x)
        let eMid = Point2D(x: 0.5 * (eLeft.x + eRight.x), y: 0.5 * (eLeft.y + eRight.y))

        // Positive roll = counterclockwise on screen (matches Apple Vision VNFaceObservation.roll).
        let landmarkRollDeg = -atan2(ux.y, ux.x) * (180.0 / Double.pi)
        let effectiveRollDeg = obsRollDeg ?? landmarkRollDeg

        if abs(landmarkRollDeg) > config.maxRollDeg || abs(effectiveRollDeg) > config.maxRollDeg {
            return failClosed(status: "pose_out_of_range")
        }

        func project(_ p: Point2D) -> (s: Double, t: Double) {
            let dx = p.x - eMid.x
            let dy = p.y - eMid.y
            return (
                s: (dx * ux.x + dy * ux.y) / iod,
                t: (dx * uy.x + dy * uy.y) / iod
            )
        }

        let eyeST = allEyes.map(project)
        let browST = allBrows.map(project)
        let noseST = noseCombined.map(project)
        let mouthApertureST = mouthForAperture.map(project)
        let mouthWidthST = mouthForWidth.map(project)
        let contourST = contourPts.map(project)

        // Jaw & facial kinematics (scale- and roll-invariant, strictly microphone-free).
        let mouthMinT = mouthApertureST.map(\.t).min() ?? 0.0
        let mouthMaxT = mouthApertureST.map(\.t).max() ?? 0.0
        let jawAperture = max(0.0, mouthMaxT - mouthMinT)

        let mouthMinS = mouthWidthST.map(\.s).min() ?? 0.0
        let mouthMaxS = mouthWidthST.map(\.s).max() ?? 0.0
        let lipStrain = max(0.0, mouthMaxS - mouthMinS)
        let mar = jawAperture / max(lipStrain, 1e-6)

        let browHeight = browST.reduce(0.0) { $0 + (-$1.t) } / Double(browST.count)

        let dJaw: Double?
        if !contourPts.isEmpty {
            let nasion: Point2D
            if !noseCrestPts.isEmpty {
                nasion = noseCrestPts.min { project($0).t < project($1).t } ?? eMid
            } else {
                nasion = eMid
            }
            let chin = contourPts.max { project($0).t < project($1).t } ?? contourPts[0]
            dJaw = hypot(chin.x - nasion.x, chin.y - nasion.y) / iod
        } else {
            dJaw = nil
        }

        let kinematics = JawKinematics(
            jawAperture: jawAperture,
            mar: mar,
            lipStrain: lipStrain,
            dJaw: dJaw,
            browHeight: browHeight,
            interocularDistancePx: iod,
            rollDeg: effectiveRollDeg,
            yawDeg: obsYawDeg,
            pitchDeg: obsPitchDeg
        )

        // Intersect upward facial midline ray `eMid + t * iod * uy` (t < 0) with primaryBox
        // to find exact hairline/upper-box ceiling independent of roll angle.
        var negativeTs: [Double] = []
        if abs(uy.y) > 1e-6 {
            let ty = (primaryBox.y - eMid.y) / (iod * uy.y)
            if ty < 0.0 { negativeTs.append(ty) }
        }
        if uy.x > 1e-6 {
            let tx = (primaryBox.x - eMid.x) / (iod * uy.x)
            if tx < 0.0 { negativeTs.append(tx) }
        } else if uy.x < -1e-6 {
            let tx = (primaryBox.x2 - eMid.x) / (iod * uy.x)
            if tx < 0.0 { negativeTs.append(tx) }
        }
        let tBoxTop = negativeTs.max() ?? -1.00

        // Forehead + glabella ROI (clears eyebrows, glasses top rim, temples, and upper hairline).
        let tEyeTop = eyeST.map(\.t).min() ?? -0.08
        let tEyeBot = eyeST.map(\.t).max() ?? 0.08
        let tBrowTop = browST.map(\.t).min() ?? -0.26
        let sBrowLeft = browST.map(\.s).min() ?? -0.60
        let sBrowRight = browST.map(\.s).max() ?? 0.60

        let upperContour = contourST.filter { $0.t <= 0.25 }
        let sContourUpperLeft = (upperContour.isEmpty ? contourST : upperContour).map(\.s).min() ?? -1.00
        let sContourUpperRight = (upperContour.isEmpty ? contourST : upperContour).map(\.s).max() ?? 1.00

        let tHairLimit = max(tBoxTop + 0.14, -1.02)
        let tFhBot = min(tBrowTop - 0.10, tEyeTop - 0.24)
        let tFhTop = max(tFhBot - 0.36, tHairLimit)
        let sFhLeft = max(max(sBrowLeft + 0.08, sContourUpperLeft + 0.15), -0.52)
        let sFhRight = min(min(sBrowRight - 0.08, sContourUpperRight - 0.15), 0.52)

        let imgW = Double(imageWidth)
        let imgH = Double(imageHeight)

        let forehead = makeOrientedROI(
            name: "forehead_glabella",
            sMin: sFhLeft,
            sMax: sFhRight,
            tMin: tFhTop,
            tMax: tFhBot,
            minSpanS: 0.25,
            minSpanT: 0.14,
            minAreaPx: config.minROIAreaPx,
            eMid: eMid,
            ux: ux,
            uy: uy,
            iod: iod,
            imageWidth: imgW,
            imageHeight: imgH
        )

        // Left & right malar cheek ROIs (clears eye sockets, glasses lower rims, nostrils, mouth & jaw edge).
        let sNoseLeft = noseST.map(\.s).min() ?? -0.18
        let sNoseRight = noseST.map(\.s).max() ?? 0.18
        let tNoseBot = noseST.map(\.t).max() ?? 0.66
        let tMouthTop = (outerLipsPts.isEmpty ? mouthApertureST : outerLipsPts.map(project)).map(\.t).min() ?? 0.88

        let cheekContour = contourST.filter { $0.t >= 0.15 && $0.t <= 0.90 }
        let sJawLeft = (cheekContour.isEmpty ? contourST : cheekContour).map(\.s).min() ?? -0.96
        let sJawRight = (cheekContour.isEmpty ? contourST : cheekContour).map(\.s).max() ?? 0.96

        let tCheekTop = max(tEyeBot + 0.26, 0.34)
        let tCheekBot = min(min(tMouthTop - 0.10, tNoseBot + 0.14), 0.78)

        let sLeftCheekLeft = max(sJawLeft + 0.14, -0.88)
        let sLeftCheekRight = min(sNoseLeft - 0.12, -0.26)
        let sRightCheekLeft = max(sNoseRight + 0.12, 0.26)
        let sRightCheekRight = min(sJawRight - 0.14, 0.88)

        let leftCheek = makeOrientedROI(
            name: "left_cheek",
            sMin: sLeftCheekLeft,
            sMax: sLeftCheekRight,
            tMin: tCheekTop,
            tMax: tCheekBot,
            minSpanS: 0.18,
            minSpanT: 0.16,
            minAreaPx: config.minROIAreaPx,
            eMid: eMid,
            ux: ux,
            uy: uy,
            iod: iod,
            imageWidth: imgW,
            imageHeight: imgH
        )

        let rightCheek = makeOrientedROI(
            name: "right_cheek",
            sMin: sRightCheekLeft,
            sMax: sRightCheekRight,
            tMin: tCheekTop,
            tMax: tCheekBot,
            minSpanS: 0.18,
            minSpanT: 0.16,
            minAreaPx: config.minROIAreaPx,
            eMid: eMid,
            ux: ux,
            uy: uy,
            iod: iod,
            imageWidth: imgW,
            imageHeight: imgH
        )

        let validROIBoxes = [forehead, leftCheek, rightCheek].filter(\.valid).map(\.boundingBox)
        let bgStrips = buildBackgroundStrips(
            primaryBox: primaryBox,
            allCandidateBoxes: allCandidateBoxes,
            roiBoxes: validROIBoxes,
            imageWidth: imageWidth,
            imageHeight: imageHeight
        )

        let anyValidROI = forehead.valid || leftCheek.valid || rightCheek.valid
        let status = anyValidROI ? "ok" : "roi_collapsed"

        return VisionROIFrameOutput(
            timestamp: safeTimestamp,
            imageWidth: imageWidth,
            imageHeight: imageHeight,
            mode: mode,
            status: status,
            valid: anyValidROI,
            trackingConfidence: safeTrackConf,
            sequenceReset: sequenceReset,
            primaryFaceBox: primaryBox,
            candidates: candidates,
            foreheadGlabella: forehead,
            leftCheek: leftCheek,
            rightCheek: rightCheek,
            leftBackground: bgStrips.left,
            rightBackground: bgStrips.right,
            kinematics: kinematics
        )
    }
}

// MARK: - Vision Provider Protocol & Live macOS Apple Vision Implementation

public protocol VisionFrameProvider: AnyObject {
    func detectFacesAndLandmarks(frame: FrameDescriptor) throws -> [VisionFaceObservationData]
    func trackObject(previousBox: VisionRect, frame: FrameDescriptor) throws -> VisionTrackingObservationData?
    func resetSequenceHandler()
}

public enum LiveAppleVisionError: Error {
    case missingPixelBuffer
}

/// Live macOS Apple Vision provider using verified macOS-available APIs only (zero `API_UNAVAILABLE(macos)`):
/// - `VNDetectFaceRectanglesRequest` (`VNDetectFaceRectanglesRequestRevision3`) for multi-face + roll/yaw/pitch
/// - `VNDetectFaceLandmarksRequest` (`VNDetectFaceLandmarksRequestRevision3`, `.constellation76Points`)
/// - `VNDetectFaceCaptureQualityRequest` (`VNDetectFaceCaptureQualityRequestRevision3`)
/// - `VNTrackObjectRequest` (`VNTrackObjectRequestRevision2`, `.fast`) over `VNSequenceRequestHandler`
public final class LiveAppleVisionProvider: VisionFrameProvider {
    private var sequenceHandler = VNSequenceRequestHandler()

    public init() {}

    public func resetSequenceHandler() {
        sequenceHandler = VNSequenceRequestHandler()
    }

    public func detectFacesAndLandmarks(frame: FrameDescriptor) throws -> [VisionFaceObservationData] {
        guard let pixelBuffer = frame.pixelBuffer else {
            throw LiveAppleVisionError.missingPixelBuffer
        }

        let handler = VNImageRequestHandler(
            cvPixelBuffer: pixelBuffer,
            orientation: frame.orientation,
            options: [:]
        )

        let rectRequest = VNDetectFaceRectanglesRequest()
        rectRequest.revision = VNDetectFaceRectanglesRequestRevision3
        try handler.perform([rectRequest])

        let rectObservations = rectRequest.results ?? []
        guard !rectObservations.isEmpty else { return [] }

        let landmarksRequest = VNDetectFaceLandmarksRequest()
        landmarksRequest.revision = VNDetectFaceLandmarksRequestRevision3
        landmarksRequest.constellation = .constellation76Points
        landmarksRequest.inputFaceObservations = rectObservations

        let qualityRequest = VNDetectFaceCaptureQualityRequest()
        qualityRequest.revision = VNDetectFaceCaptureQualityRequestRevision3
        qualityRequest.inputFaceObservations = rectObservations

        try handler.perform([landmarksRequest, qualityRequest])

        let landmarkResults = landmarksRequest.results ?? []
        let qualityResults = qualityRequest.results ?? []

        var qualityByUUID: [UUID: Double] = [:]
        qualityByUUID.reserveCapacity(qualityResults.count)
        for qObs in qualityResults {
            if let q = qObs.faceCaptureQuality {
                qualityByUUID[qObs.uuid] = Double(q)
            }
        }

        var output: [VisionFaceObservationData] = []
        output.reserveCapacity(landmarkResults.count)
        for obs in landmarkResults {
            let quality = qualityByUUID[obs.uuid] ?? obs.faceCaptureQuality.map { Double($0) }
            let rollDeg = obs.roll.map { $0.doubleValue * (180.0 / Double.pi) }
            let yawDeg = obs.yaw.map { $0.doubleValue * (180.0 / Double.pi) }
            let pitchDeg = obs.pitch.map { $0.doubleValue * (180.0 / Double.pi) }
            let landmarks = obs.landmarks.map(Self.extractLandmarks)
            output.append(
                VisionFaceObservationData(
                    boundingBox: VisionRect(obs.boundingBox),
                    confidence: Double(obs.confidence),
                    rollDeg: rollDeg,
                    yawDeg: yawDeg,
                    pitchDeg: pitchDeg,
                    captureQuality: quality,
                    landmarks: landmarks
                )
            )
        }
        return output
    }

    public func trackObject(
        previousBox: VisionRect,
        frame: FrameDescriptor
    ) throws -> VisionTrackingObservationData? {
        guard let pixelBuffer = frame.pixelBuffer else {
            throw LiveAppleVisionError.missingPixelBuffer
        }
        guard previousBox.isValid else { return nil }

        let inputObservation = VNDetectedObjectObservation(boundingBox: previousBox.cgRect)
        let trackRequest = VNTrackObjectRequest(detectedObjectObservation: inputObservation)
        trackRequest.revision = VNTrackObjectRequestRevision2
        trackRequest.trackingLevel = .fast

        try sequenceHandler.perform([trackRequest], on: pixelBuffer, orientation: frame.orientation)
        guard let tracked = trackRequest.results?.first as? VNDetectedObjectObservation else {
            return nil
        }
        let rect = VisionRect(tracked.boundingBox)
        guard rect.isValid else { return nil }
        return VisionTrackingObservationData(
            boundingBox: rect,
            confidence: Double(tracked.confidence)
        )
    }

    private static func convertPoints(_ region: VNFaceLandmarkRegion2D?) -> [Point2D] {
        guard let region else { return [] }
        return region.normalizedPoints.map { Point2D(x: Double($0.x), y: Double($0.y)) }
    }

    private static func extractLandmarks(_ landmarks: VNFaceLandmarks2D) -> FaceLandmarksInput {
        FaceLandmarksInput(
            leftEye: convertPoints(landmarks.leftEye),
            rightEye: convertPoints(landmarks.rightEye),
            leftPupil: convertPoints(landmarks.leftPupil),
            rightPupil: convertPoints(landmarks.rightPupil),
            leftEyebrow: convertPoints(landmarks.leftEyebrow),
            rightEyebrow: convertPoints(landmarks.rightEyebrow),
            nose: convertPoints(landmarks.nose),
            noseCrest: convertPoints(landmarks.noseCrest),
            outerLips: convertPoints(landmarks.outerLips),
            innerLips: convertPoints(landmarks.innerLips),
            faceContour: convertPoints(landmarks.faceContour)
        )
    }
}

// MARK: - Hybrid 3-5 Hz Keyframe + 30 Hz Tracker Cadence Pipeline

public final class VisionFaceROIPipeline {
    public let provider: VisionFrameProvider
    public let config: VisionROIConfig

    public private(set) var lastTimestamp: Double?
    public private(set) var lastKeyframeTimestamp: Double?
    public private(set) var framesSinceKeyframe: Int = 0
    public private(set) var trackedVisionBox: VisionRect?
    public private(set) var cachedPrimaryObservation: VisionFaceObservationData?

    public private(set) var keyframeCount: Int = 0
    public private(set) var trackedFrameCount: Int = 0
    public private(set) var sequenceResetCount: Int = 0

    public init(provider: VisionFrameProvider, config: VisionROIConfig = VisionROIConfig()) {
        self.provider = provider
        self.config = config
    }

    public func reset() {
        lastTimestamp = nil
        lastKeyframeTimestamp = nil
        framesSinceKeyframe = 0
        trackedVisionBox = nil
        cachedPrimaryObservation = nil
        provider.resetSequenceHandler()
        sequenceResetCount += 1
    }

    public func process(frame: FrameDescriptor) throws -> VisionROIFrameOutput {
        guard frame.timestamp.isFinite, frame.width > 0, frame.height > 0 else {
            return VisionROIGeometry.computeFrameOutput(
                timestamp: frame.timestamp,
                imageWidth: frame.width,
                imageHeight: frame.height,
                mode: "reset",
                trackingConfidence: 0.0,
                sequenceReset: false,
                observations: [],
                config: config
            )
        }

        var didResetSequence = false
        var forceKeyframe = false

        if let prevTs = lastTimestamp {
            let dt = frame.timestamp - prevTs
            if dt <= 0.0 || dt > config.maxFrameGapSeconds {
                // Discontinuity matching Camera.swift / capture.py (> 0.55 s or non-monotonic clock).
                trackedVisionBox = nil
                cachedPrimaryObservation = nil
                lastKeyframeTimestamp = nil
                framesSinceKeyframe = 0
                provider.resetSequenceHandler()
                sequenceResetCount += 1
                didResetSequence = true
                forceKeyframe = true
            }
        }
        lastTimestamp = frame.timestamp

        if trackedVisionBox == nil || cachedPrimaryObservation == nil {
            forceKeyframe = true
        } else if let kfTs = lastKeyframeTimestamp,
                  (frame.timestamp - kfTs) >= (config.keyframeIntervalSeconds - 1e-9)
        {
            forceKeyframe = true
        } else if framesSinceKeyframe >= config.maxTrackedFramesWithoutKeyframe {
            forceKeyframe = true
        }

        if !forceKeyframe, let prevBox = trackedVisionBox, var cachedObs = cachedPrimaryObservation {
            if let tracked = try provider.trackObject(previousBox: prevBox, frame: frame),
               tracked.boundingBox.isValid,
               tracked.confidence.isFinite,
               tracked.confidence >= config.minTrackingConfidence
            {
                let a = min(max(config.boxSmoothAlpha, 0.0), 1.0)
                let smoothed = VisionRect(
                    x: (1.0 - a) * prevBox.x + a * tracked.boundingBox.x,
                    y: (1.0 - a) * prevBox.y + a * tracked.boundingBox.y,
                    width: (1.0 - a) * prevBox.width + a * tracked.boundingBox.width,
                    height: (1.0 - a) * prevBox.height + a * tracked.boundingBox.height
                )
                trackedVisionBox = smoothed
                cachedObs.boundingBox = smoothed
                cachedObs.confidence = tracked.confidence
                cachedPrimaryObservation = cachedObs
                framesSinceKeyframe += 1
                trackedFrameCount += 1
                return VisionROIGeometry.computeFrameOutput(
                    timestamp: frame.timestamp,
                    imageWidth: frame.width,
                    imageHeight: frame.height,
                    mode: "tracked",
                    trackingConfidence: tracked.confidence,
                    sequenceReset: didResetSequence,
                    observations: [cachedObs],
                    config: config
                )
            } else {
                // Tracking failed or fell below confidence floor: fail closed & immediately re-detect keyframe.
                trackedVisionBox = nil
                cachedPrimaryObservation = nil
                provider.resetSequenceHandler()
                sequenceResetCount += 1
                didResetSequence = true
            }
        }

        // Keyframe detection: refresh VNSequenceRequestHandler so internal optical-flow caches stay bounded.
        if !didResetSequence {
            provider.resetSequenceHandler()
            sequenceResetCount += 1
            didResetSequence = true
        }

        let observations = try provider.detectFacesAndLandmarks(frame: frame)
        keyframeCount += 1
        lastKeyframeTimestamp = frame.timestamp
        framesSinceKeyframe = 0

        let sorted = VisionROIGeometry.buildSortedCandidates(
            observations,
            imageWidth: frame.width,
            imageHeight: frame.height
        )
        if let primary = sorted.first {
            trackedVisionBox = primary.observation.boundingBox
            cachedPrimaryObservation = primary.observation
        } else {
            trackedVisionBox = nil
            cachedPrimaryObservation = nil
        }

        let primaryConf = sorted.first?.candidate.confidence ?? 0.0
        return VisionROIGeometry.computeFrameOutput(
            timestamp: frame.timestamp,
            imageWidth: frame.width,
            imageHeight: frame.height,
            mode: "keyframe",
            trackingConfidence: primaryConf,
            sequenceReset: didResetSequence,
            observations: observations,
            config: config
        )
    }
}

// MARK: - C-ABI JSON Bridge (Offline Cross-Language Parity & Camera.dylib Contract)

public struct VisionROIJSONRequest: Codable, Sendable {
    public var timestamp: Double
    public var imageWidth: Int
    public var imageHeight: Int
    public var mode: String?
    public var trackingConfidence: Double?
    public var sequenceReset: Bool?
    public var observations: [VisionFaceObservationData]
    public var config: VisionROIConfig?

    enum CodingKeys: String, CodingKey {
        case timestamp
        case imageWidth = "image_width"
        case imageHeight = "image_height"
        case mode
        case trackingConfidence = "tracking_confidence"
        case sequenceReset = "sequence_reset"
        case observations
        case config
    }
}

public struct ScriptedFrameStep: Codable, Sendable {
    public var timestamp: Double
    public var imageWidth: Int
    public var imageHeight: Int
    public var keyframeObservations: [VisionFaceObservationData]?
    public var trackedObservation: VisionTrackingObservationData?

    enum CodingKeys: String, CodingKey {
        case timestamp
        case imageWidth = "image_width"
        case imageHeight = "image_height"
        case keyframeObservations = "keyframe_observations"
        case trackedObservation = "tracked_observation"
    }
}

public struct VisionROISequenceJSONRequest: Codable, Sendable {
    public var config: VisionROIConfig?
    public var steps: [ScriptedFrameStep]
}

public struct VisionROISequenceJSONResponse: Codable, Sendable {
    public var frames: [VisionROIFrameOutput]
    public var keyframeCount: Int
    public var trackedFrameCount: Int
    public var sequenceResetCount: Int

    enum CodingKeys: String, CodingKey {
        case frames
        case keyframeCount = "keyframe_count"
        case trackedFrameCount = "tracked_frame_count"
        case sequenceResetCount = "sequence_reset_count"
    }
}

private final class ScriptedVisionFrameProvider: VisionFrameProvider {
    private var currentStep: ScriptedFrameStep?
    private(set) var resets: Int = 0

    func setStep(_ step: ScriptedFrameStep) {
        currentStep = step
    }

    func detectFacesAndLandmarks(frame: FrameDescriptor) throws -> [VisionFaceObservationData] {
        currentStep?.keyframeObservations ?? []
    }

    func trackObject(previousBox: VisionRect, frame: FrameDescriptor) throws -> VisionTrackingObservationData? {
        currentStep?.trackedObservation
    }

    func resetSequenceHandler() {
        resets += 1
    }
}

private func makeJSONDecoder() -> JSONDecoder {
    let decoder = JSONDecoder()
    decoder.nonConformingFloatDecodingStrategy = .convertFromString(
        positiveInfinity: "Infinity",
        negativeInfinity: "-Infinity",
        nan: "NaN"
    )
    return decoder
}

private func makeJSONEncoder() -> JSONEncoder {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    return encoder
}

@_cdecl("vision_roi_abi_version")
public func visionROIAbiVersion() -> Int32 {
    1
}

/// Evaluate one frame JSON packet via pure Swift geometry engine and write JSON into `outPtr`.
/// Returns byte count written on success, or negative error code:
/// -1 invalid arguments, -2 JSON decode error, -3 JSON encode error, -4 output buffer too small.
@_cdecl("vision_roi_evaluate_frame_json")
public func visionROIEvaluateFrameJSON(
    _ inPtr: UnsafePointer<UInt8>?,
    _ inLen: Int,
    _ outPtr: UnsafeMutablePointer<UInt8>?,
    _ outCap: Int
) -> Int32 {
    guard let inPtr, inLen > 0, let outPtr, outCap > 0 else { return -1 }
    let inData = Data(bytes: inPtr, count: inLen)
    let req: VisionROIJSONRequest
    do {
        req = try makeJSONDecoder().decode(VisionROIJSONRequest.self, from: inData)
    } catch {
        return -2
    }

    let result = VisionROIGeometry.computeFrameOutput(
        timestamp: req.timestamp,
        imageWidth: req.imageWidth,
        imageHeight: req.imageHeight,
        mode: req.mode ?? "keyframe",
        trackingConfidence: req.trackingConfidence ?? 1.0,
        sequenceReset: req.sequenceReset ?? false,
        observations: req.observations,
        config: req.config ?? VisionROIConfig()
    )

    guard let outData = try? makeJSONEncoder().encode(result) else { return -3 }
    guard outData.count <= outCap else { return -4 }
    outData.copyBytes(to: outPtr, count: outData.count)
    return Int32(outData.count)
}

/// Run a scripted multi-frame sequence through `VisionFaceROIPipeline` and write JSON into `outPtr`.
@_cdecl("vision_roi_run_sequence_json")
public func visionROIRunSequenceJSON(
    _ inPtr: UnsafePointer<UInt8>?,
    _ inLen: Int,
    _ outPtr: UnsafeMutablePointer<UInt8>?,
    _ outCap: Int
) -> Int32 {
    guard let inPtr, inLen > 0, let outPtr, outCap > 0 else { return -1 }
    let inData = Data(bytes: inPtr, count: inLen)
    let req: VisionROISequenceJSONRequest
    do {
        req = try makeJSONDecoder().decode(VisionROISequenceJSONRequest.self, from: inData)
    } catch {
        return -2
    }

    let provider = ScriptedVisionFrameProvider()
    let pipeline = VisionFaceROIPipeline(provider: provider, config: req.config ?? VisionROIConfig())
    var outputs: [VisionROIFrameOutput] = []
    outputs.reserveCapacity(req.steps.count)

    for step in req.steps {
        provider.setStep(step)
        let desc = FrameDescriptor(
            timestamp: step.timestamp,
            width: step.imageWidth,
            height: step.imageHeight
        )
        guard let out = try? pipeline.process(frame: desc) else { return -3 }
        outputs.append(out)
    }

    let resp = VisionROISequenceJSONResponse(
        frames: outputs,
        keyframeCount: pipeline.keyframeCount,
        trackedFrameCount: pipeline.trackedFrameCount,
        sequenceResetCount: pipeline.sequenceResetCount
    )
    guard let outData = try? makeJSONEncoder().encode(resp) else { return -3 }
    guard outData.count <= outCap else { return -4 }
    outData.copyBytes(to: outPtr, count: outData.count)
    return Int32(outData.count)
}

private final class LiveVisionBridgeState: @unchecked Sendable {
    private let lock = NSLock()
    private var pipeline: VisionFaceROIPipeline?

    func processBGRA(
        bgraPtr: UnsafePointer<UInt8>,
        width: Int,
        height: Int,
        bytesPerRow: Int,
        timestamp: Double
    ) -> VisionROIFrameOutput? {
        guard width > 0, height > 0, bytesPerRow >= width * 4, timestamp.isFinite else {
            return nil
        }
        var pixelBuffer: CVPixelBuffer?
        let status = CVPixelBufferCreate(
            kCFAllocatorDefault,
            width,
            height,
            kCVPixelFormatType_32BGRA,
            nil,
            &pixelBuffer
        )
        guard status == kCVReturnSuccess, let pixelBuffer else { return nil }
        guard CVPixelBufferLockBaseAddress(pixelBuffer, []) == kCVReturnSuccess else { return nil }
        guard let dstBase = CVPixelBufferGetBaseAddress(pixelBuffer) else {
            CVPixelBufferUnlockBaseAddress(pixelBuffer, [])
            return nil
        }
        let dstStride = CVPixelBufferGetBytesPerRow(pixelBuffer)
        let rowBytes = width * 4
        for y in 0..<height {
            memcpy(dstBase.advanced(by: y * dstStride), bgraPtr.advanced(by: y * bytesPerRow), rowBytes)
        }
        CVPixelBufferUnlockBaseAddress(pixelBuffer, [])

        lock.lock()
        defer { lock.unlock() }
        if pipeline == nil {
            pipeline = VisionFaceROIPipeline(provider: LiveAppleVisionProvider(), config: VisionROIConfig())
        }
        guard let active = pipeline else { return nil }
        let desc = FrameDescriptor(
            timestamp: timestamp,
            width: width,
            height: height,
            pixelBuffer: pixelBuffer
        )
        return try? active.process(frame: desc)
    }

    func reset() {
        lock.lock()
        defer { lock.unlock() }
        pipeline?.reset()
    }
}

private let liveVisionState = LiveVisionBridgeState()

/// Process a single caller-supplied BGRA pixel buffer through the lazy Apple Vision pipeline.
/// Only invoked when `MIRRXOR_VISION_ROI=1` is opted in; allocates zero Vision state when unused.
/// Returns byte count written on success, or negative error code:
/// -1 invalid arguments, -3 Vision pipeline or JSON encode error, -4 output buffer too small.
@_cdecl("vision_roi_process_bgra")
public func visionROIProcessBGRA(
    _ bgraPtr: UnsafePointer<UInt8>?,
    _ width: Int,
    _ height: Int,
    _ bytesPerRow: Int,
    _ timestamp: Double,
    _ outPtr: UnsafeMutablePointer<UInt8>?,
    _ outCap: Int
) -> Int32 {
    guard let bgraPtr, width > 0, height > 0, bytesPerRow >= width * 4,
          timestamp.isFinite, let outPtr, outCap > 0
    else {
        return -1
    }
    guard let result = liveVisionState.processBGRA(
        bgraPtr: bgraPtr,
        width: width,
        height: height,
        bytesPerRow: bytesPerRow,
        timestamp: timestamp
    ) else {
        return -3
    }
    guard let outData = try? makeJSONEncoder().encode(result) else { return -3 }
    guard outData.count <= outCap else { return -4 }
    outData.copyBytes(to: outPtr, count: outData.count)
    return Int32(outData.count)
}

/// Reset the lazy live Vision pipeline state (teardown, gap, or discontinuity).
@_cdecl("vision_roi_reset")
public func visionROIReset() {
    liveVisionState.reset()
}
