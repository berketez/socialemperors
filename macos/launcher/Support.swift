import AppKit
import Darwin

/// Static configuration. Values that also appear in the build (bundle id, version, server path)
/// are read from Info.plist, which app/build.sh generates from one set of variables.
enum AppInfo {
    static var bundleIdentifier: String { Bundle.main.bundleIdentifier ?? "com.berke.socialempires" }
    static var displayName: String {
        (Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String) ?? "Social Empires"
    }
    static var version: String {
        (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String) ?? "dev"
    }
    /// Server executable, relative to Contents/Resources (Info.plist key SEServerExecutable).
    static var serverRelativePath: String {
        (Bundle.main.object(forInfoDictionaryKey: "SEServerExecutable") as? String) ?? "server/se-server"
    }

    static let portRange: ClosedRange<Int> = 5050...5070
    static let healthPollInterval: TimeInterval = 0.2
    static let startupTimeout: TimeInterval = 60
    static let shutdownGrace: TimeInterval = 5
    /// Upper bound for the quit-time save wait the game page asks for (SE_APP.beginSaving; normally push_time + 1 s).
    static let maxSaveFlushWait: TimeInterval = 12
    static let host = "127.0.0.1"
}

enum Paths {
    /// ~/Library/Application Support/SocialEmpires (saves, logs, cache, mods ...).
    static let dataDir: URL = {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Library/Application Support")
        // test hook: SE_APP_DATA_DIR=<dir> runs the app on a throwaway data dir (real saves untouched)
        if let override = ProcessInfo.processInfo.environment["SE_APP_DATA_DIR"], !override.isEmpty {
            return URL(fileURLWithPath: override, isDirectory: true)
        }
        return base.appendingPathComponent("SocialEmpires", isDirectory: true)
    }()

    static var logsDir: URL { dataDir.appendingPathComponent("logs", isDirectory: true) }
    static var savesDir: URL { dataDir.appendingPathComponent("saves", isDirectory: true) }
    static var lockFile: URL { dataDir.appendingPathComponent(".launcher.lock") }

    /// logs/server-YYYYMMDD.log (local date)
    static func serverLogFile(for date: Date = Date()) -> URL {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyyMMdd"
        return logsDir.appendingPathComponent("server-\(f.string(from: date)).log")
    }

    static var serverExecutable: URL? {
        Bundle.main.resourceURL?.appendingPathComponent(AppInfo.serverRelativePath)
    }

    static func ensureDirectories() throws {
        let fm = FileManager.default
        try fm.createDirectory(at: dataDir, withIntermediateDirectories: true)
        try fm.createDirectory(at: logsDir, withIntermediateDirectories: true)
        try fm.createDirectory(at: savesDir, withIntermediateDirectories: true)
    }
}

enum PortFinder {
    /// First port in `range` that nobody answers on and that we can bind on 127.0.0.1.
    static func firstFree(in range: ClosedRange<Int>) -> Int? {
        range.first { isFree($0) }
    }

    static func isFree(_ port: Int) -> Bool {
        if somethingListens(on: port) { return false }
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        // Same option the Python server uses (werkzeug), so a TIME_WAIT leftover is not "busy".
        var yes: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        var addr = loopback(port)
        let rc = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return rc == 0 && listen(fd, 1) == 0
    }

    private static func somethingListens(on port: Int) -> Bool {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        var addr = loopback(port)
        let rc = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return rc == 0
    }

    private static func loopback(_ port: Int) -> sockaddr_in {
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = in_port_t(UInt16(port).bigEndian)
        addr.sin_addr.s_addr = inet_addr(AppInfo.host)
        return addr
    }
}

/// Single-instance guard: flock() on a file in the data dir. The lock is released by the kernel
/// when the launcher exits (also on crash/SIGKILL). O_CLOEXEC keeps it out of the server child.
final class InstanceLock {
    private var fd: Int32 = -1

    func acquire(at url: URL) -> Bool {
        fd = open(url.path, O_CREAT | O_RDWR | O_CLOEXEC, 0o644)
        guard fd >= 0 else { return true }  // cannot create the file: do not block the start
        if flock(fd, LOCK_EX | LOCK_NB) != 0 {
            close(fd)
            fd = -1
            return false
        }
        let pid = "\(getpid())\n"
        ftruncate(fd, 0)
        _ = pid.withCString { write(fd, $0, strlen($0)) }
        return true
    }
}
