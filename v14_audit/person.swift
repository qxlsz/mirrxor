// Person mask for raw RGB frames, on this Mac, nothing leaves it.
// stdin: int32 width, int32 height, then frames of width*height*3 bytes. stdout per frame: int32 mask width, int32 mask height, mask bytes (0 to 255).
import CoreVideo
import Foundation
import Vision

func read(_ n: Int) -> Data? {
    var d = Data(capacity: n)
    while d.count < n {
        let part = FileHandle.standardInput.readData(ofLength: n - d.count)
        if part.isEmpty { return nil }
        d.append(part)
    }
    return d
}
func number(_ v: Int32) -> Data { withUnsafeBytes(of: v.littleEndian) { Data($0) } }

let head = read(8)!
let width = Int(head.withUnsafeBytes { $0.load(fromByteOffset: 0, as: Int32.self) }), height = Int(head.withUnsafeBytes { $0.load(fromByteOffset: 4, as: Int32.self) })
let request = VNGeneratePersonSegmentationRequest()
request.qualityLevel = .accurate
request.outputPixelFormat = kCVPixelFormatType_OneComponent8
while let frame = read(width * height * 3) {
    var made: CVPixelBuffer?
    CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_32BGRA, [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary, &made)
    let buffer = made!
    CVPixelBufferLockBaseAddress(buffer, [])
    let row = CVPixelBufferGetBytesPerRow(buffer), out = CVPixelBufferGetBaseAddress(buffer)!.assumingMemoryBound(to: UInt8.self)
    frame.withUnsafeBytes { raw in
        let p = raw.bindMemory(to: UInt8.self)
        for y in 0..<height {
            for x in 0..<width {
                let i = (y * width + x) * 3, o = y * row + x * 4
                out[o] = p[i + 2]; out[o + 1] = p[i + 1]; out[o + 2] = p[i]; out[o + 3] = 255
            }
        }
    }
    CVPixelBufferUnlockBaseAddress(buffer, [])
    try VNImageRequestHandler(cvPixelBuffer: buffer, options: [:]).perform([request])
    let mask = request.results!.first!.pixelBuffer
    CVPixelBufferLockBaseAddress(mask, .readOnly)
    let mw = CVPixelBufferGetWidth(mask), mh = CVPixelBufferGetHeight(mask), stride = CVPixelBufferGetBytesPerRow(mask)
    let base = CVPixelBufferGetBaseAddress(mask)!
    var result = number(Int32(mw)) + number(Int32(mh))
    for y in 0..<mh { result.append(Data(bytes: base + y * stride, count: mw)) }
    CVPixelBufferUnlockBaseAddress(mask, .readOnly)
    FileHandle.standardOutput.write(result)
}
