// Renders the 1024x1024 app icon master: game artwork on a macOS-style rounded-square background.
// Usage: make_icon <artwork.png> <out.png>
import AppKit

let args = CommandLine.arguments
guard args.count == 3, let art = NSImage(contentsOfFile: args[1]) else {
    FileHandle.standardError.write("usage: make_icon <artwork.png> <out.png>\n".data(using: .utf8)!)
    exit(2)
}

let size = 1024
guard let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size,
                                 bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                 colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
      let gctx = NSGraphicsContext(bitmapImageRep: rep) else { exit(1) }
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = gctx
gctx.imageInterpolation = .high
let cg = gctx.cgContext
cg.clear(CGRect(x: 0, y: 0, width: size, height: size))

func rgb(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> NSColor {
    NSColor(deviceRed: r / 255, green: g / 255, blue: b / 255, alpha: a)
}

// Apple icon grid: 824x824 body centred in 1024, corner radius ~185
let body = NSRect(x: 100, y: 100, width: 824, height: 824)
let shape = NSBezierPath(roundedRect: body, xRadius: 185, yRadius: 185)

// drop shadow under the body
NSGraphicsContext.saveGraphicsState()
let shadow = NSShadow()
shadow.shadowColor = rgb(0, 0, 0, 0.35)
shadow.shadowBlurRadius = 24
shadow.shadowOffset = NSSize(width: 0, height: -12)
shadow.set()
rgb(20, 30, 70).setFill()
shape.fill()
NSGraphicsContext.restoreGraphicsState()

// body: deep royal-blue vertical gradient + warm glow behind the artwork
NSGraphicsContext.saveGraphicsState()
shape.addClip()
NSGradient(colors: [rgb(52, 92, 178), rgb(28, 46, 112), rgb(14, 20, 56)],
           atLocations: [0, 0.55, 1], colorSpace: .deviceRGB)!
    .draw(in: body, angle: -90)
NSGradient(colors: [rgb(255, 214, 110, 0.55), rgb(255, 190, 80, 0.0)])!
    .draw(fromCenter: NSPoint(x: 512, y: 540), radius: 0,
          toCenter: NSPoint(x: 512, y: 540), radius: 420, options: [])
// light sheen on the upper half
NSGradient(colors: [rgb(255, 255, 255, 0.16), rgb(255, 255, 255, 0.0)])!
    .draw(in: NSRect(x: body.minX, y: body.midY, width: body.width, height: body.height / 2), angle: -90)
NSGraphicsContext.restoreGraphicsState()

// thin inner rim
NSGraphicsContext.saveGraphicsState()
let rim = NSBezierPath(roundedRect: body.insetBy(dx: 3, dy: 3), xRadius: 182, yRadius: 182)
rim.lineWidth = 6
rgb(255, 255, 255, 0.12).setStroke()
rim.stroke()
NSGraphicsContext.restoreGraphicsState()

// artwork, fitted into a 660x660 box, with its own soft shadow
let box = NSRect(x: 182, y: 170, width: 660, height: 660)
let scale = min(box.width / art.size.width, box.height / art.size.height)
let drawSize = NSSize(width: art.size.width * scale, height: art.size.height * scale)
let drawRect = NSRect(x: box.midX - drawSize.width / 2, y: box.midY - drawSize.height / 2,
                      width: drawSize.width, height: drawSize.height)
NSGraphicsContext.saveGraphicsState()
let artShadow = NSShadow()
artShadow.shadowColor = rgb(0, 0, 0, 0.45)
artShadow.shadowBlurRadius = 18
artShadow.shadowOffset = NSSize(width: 0, height: -10)
artShadow.set()
art.draw(in: drawRect, from: .zero, operation: .sourceOver, fraction: 1)
NSGraphicsContext.restoreGraphicsState()

NSGraphicsContext.restoreGraphicsState()
guard let png = rep.representation(using: .png, properties: [:]) else { exit(1) }
do {
    try png.write(to: URL(fileURLWithPath: args[2]))
} catch {
    FileHandle.standardError.write("cannot write \(args[2]): \(error)\n".data(using: .utf8)!)
    exit(1)
}
