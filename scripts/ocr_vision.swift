import Foundation
import Vision
import ImageIO
import CoreGraphics

struct Line: Codable {
    let text: String
    let conf: Float
    let x: Double
    let y: Double
    let w: Double
    let h: Double
    let teal: Double
}

struct Box: Codable {
    let x: Double
    let y: Double
    let w: Double
    let h: Double
    let text: String
    let lines: [String]
}

func tealFraction(_ cg: CGImage, _ bbox: CGRect) -> Double {
    let W = cg.width, H = cg.height
    let px = max(0, Int(bbox.minX * CGFloat(W)))
    let py = max(0, Int((1 - bbox.maxY) * CGFloat(H)))
    let pw = min(W - px, max(1, Int(bbox.width * CGFloat(W))))
    let ph = min(H - py, max(1, Int(bbox.height * CGFloat(H))))
    guard pw > 0, ph > 0 else { return 0 }
    guard let data = cg.dataProvider?.data, let ptr = CFDataGetBytePtr(data) else { return 0 }
    let bpr = cg.bytesPerRow
    let bpp = cg.bitsPerPixel / 8
    guard cg.bitsPerComponent == 8 else { return 0 }
    var teal = 0, total = 0
    let step = max(1, min(pw, ph) / 12)
    var yy = py
    while yy < py + ph {
        var xx = px
        while xx < px + pw {
            let off = yy * bpr + xx * bpp
            let r = Int(ptr[off]), g = Int(ptr[off+1]), b = Int(ptr[off+2])
            if g > r + 25 && b > r + 20 && abs(g - b) < 45 && g > 110 && g < 215 && r < 140 {
                teal += 1
            }
            total += 1
            xx += step
        }
        yy += step
    }
    return total > 0 ? Double(teal) / Double(total) : 0
}

func ocrLines(_ cg: CGImage, minHeight: Double = 0.004) -> [Line] {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false
    req.minimumTextHeight = Float(minHeight)
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    do { try handler.perform([req]) } catch { return [] }
    var lines: [Line] = []
    for obs in (req.results ?? []) {
        guard let cand = obs.topCandidates(1).first else { continue }
        let bb = obs.boundingBox
        lines.append(Line(text: cand.string, conf: cand.confidence,
                          x: Double(bb.minX), y: Double(1 - bb.maxY), w: Double(bb.width), h: Double(bb.height),
                          teal: 0))
    }
    lines.sort { a, b in (a.y, a.x) < (b.y, b.x) }
    return lines
}

func findTealBoxes(_ cg: CGImage) -> [(x: Int, y: Int, w: Int, h: Int)] {
    let W = cg.width, H = cg.height
    guard let data = cg.dataProvider?.data, let ptr = CFDataGetBytePtr(data) else { return [] }
    let bpr = cg.bytesPerRow
    let bpp = cg.bitsPerPixel / 8
    let scale = 4
    let gw = W / scale, gh = H / scale
    var mask = [UInt8](repeating: 0, count: gw * gh)
    for gy in 0..<gh {
        let y = gy * scale + scale / 2
        for gx in 0..<gw {
            let x = gx * scale + scale / 2
            let off = y * bpr + x * bpp
            let r = Int(ptr[off]), g = Int(ptr[off+1]), b = Int(ptr[off+2])
            if g > r + 25 && b > r + 20 && abs(g - b) < 45 && g > 110 && g < 215 && r < 140 {
                mask[gy * gw + gx] = 1
            }
        }
    }
    var visited = [UInt8](repeating: 0, count: gw * gh)
    var boxes: [(Int, Int, Int, Int)] = []
    var stack = [Int]()
    for gy in 0..<gh {
        for gx in 0..<gw {
            let start = gy * gw + gx
            if mask[start] == 0 || visited[start] == 1 { continue }
            stack.removeAll(keepingCapacity: true)
            stack.append(start)
            visited[start] = 1
            var minx = gx, maxx = gx, miny = gy, maxy = gy, count = 0
            while let cur = stack.popLast() {
                let cy = cur / gw, cx = cur % gw
                count += 1
                if cx < minx { minx = cx }
                if cx > maxx { maxx = cx }
                if cy < miny { miny = cy }
                if cy > maxy { maxy = cy }
                for (dx, dy) in [(1,0),(-1,0),(0,1),(0,-1)] {
                    let nx = cx + dx, ny = cy + dy
                    if nx < 0 || ny < 0 || nx >= gw || ny >= gh { continue }
                    let ni = ny * gw + nx
                    if mask[ni] == 1 && visited[ni] == 0 {
                        visited[ni] = 1
                        stack.append(ni)
                    }
                }
            }
            if count >= 120 && (maxx - minx) >= 20 && (maxy - miny) >= 8 {
                boxes.append((minx * scale, miny * scale, (maxx - minx + 1) * scale, (maxy - miny + 1) * scale))
            }
        }
    }
    boxes.sort { a, b in (a.1, a.0) < (b.1, b.0) }
    return boxes
}

func process(_ path: String) {
    let url = URL(fileURLWithPath: path)
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
          let cg = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        FileHandle.standardError.write("cannot load \(path)\n".data(using: .utf8)!)
        return
    }
    let W = cg.width, H = cg.height
    let cs = CGColorSpaceCreateDeviceRGB()
    guard let ctx = CGContext(data: nil, width: W, height: H, bitsPerComponent: 8, bytesPerRow: W * 4,
                              space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return }
    ctx.draw(cg, in: CGRect(x: 0, y: 0, width: W, height: H))
    guard let rgba = ctx.makeImage() else { return }

    let lines = ocrLines(rgba)
    var lineOut: [[String: Any]] = []
    for l in lines {
        let t = tealFraction(rgba, CGRect(x: l.x, y: 1 - l.y - l.h, width: l.w, height: l.h))
        lineOut.append(["text": l.text, "conf": l.conf, "x": l.x, "y": l.y, "w": l.w, "h": l.h, "teal": t])
    }

    var boxOut: [[String: Any]] = []
    for b in findTealBoxes(rgba) {
        let pad = 12
        let x = max(0, b.x - pad), y = max(0, b.y - pad)
        let w = min(W - x, b.w + pad * 2), h = min(H - y, b.h + pad * 2)
        guard w > 20, h > 20, let crop = rgba.cropping(to: CGRect(x: x, y: y, width: w, height: h)) else { continue }
        let bl = ocrLines(crop, minHeight: 0.008)
        let texts = bl.map { $0.text.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        if texts.isEmpty { continue }
        boxOut.append([
            "x": Double(x) / Double(W), "y": Double(y) / Double(H),
            "w": Double(w) / Double(W), "h": Double(h) / Double(H),
            "text": texts.joined(separator: " "),
            "lines": texts,
        ])
    }

    let out: [String: Any] = ["file": path, "width": W, "height": H, "lines": lineOut, "teal_boxes": boxOut]
    if let d = try? JSONSerialization.data(withJSONObject: out, options: []),
       let s = String(data: d, encoding: .utf8) {
        print(s)
    }
}

let args = Array(CommandLine.arguments.dropFirst())
for p in args { process(p) }
