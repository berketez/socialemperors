import AppKit
import Darwin

/// Starts the frozen Python server as a child process, waits for GET /healthz and stops it again.
///
/// Orphan protection: the child gets SE_PARENT_PID=<launcher pid>. A PyInstaller runtime hook in
/// the server (app/pyi_rth_se_app.py) polls getppid() every 0.5 s and exits when the launcher is
/// gone, so the server also dies if the launcher crashes or is SIGKILLed.
@MainActor
final class ServerController {
    enum Failure {
        case missingExecutable(String)
        case noFreePort
        case launchFailed(String)
        case exitedDuringStartup(Int32)
        case timedOut
        case crashed(Int32)

        var title: String {
            if case .crashed = self { return "Oyun sunucusu durdu" }
            return "Oyun başlatılamadı"
        }

        var message: String {
            switch self {
            case .missingExecutable(let path):
                return "Oyun sunucusu uygulamanın içinde bulunamadı.\n\(path)"
            case .noFreePort:
                return "\(AppInfo.portRange.lowerBound)–\(AppInfo.portRange.upperBound) arasında boş bir port bulunamadı. Başka bir program bu portları kullanıyor olabilir."
            case .launchFailed(let reason):
                return "Oyun sunucusu başlatılamadı: \(reason)"
            case .exitedDuringStartup(let code):
                return "Oyun sunucusu açılırken kapandı (çıkış kodu \(code)). Ayrıntılar sunucu günlüğünde."
            case .timedOut:
                return "Oyun sunucusu \(Int(AppInfo.startupTimeout)) saniye içinde yanıt vermedi."
            case .crashed(let code):
                return "Oyun sunucusu beklenmedik şekilde kapandı (çıkış kodu \(code)). Kaydedilmemiş son hamleler kaybolmuş olabilir; ayrıntılar sunucu günlüğünde."
            }
        }
    }

    var onReady: ((Int) -> Void)?
    var onFailure: ((Failure) -> Void)?

    private(set) var port: Int = 0
    private(set) var logURL: URL = Paths.serverLogFile()
    private var process: Process?
    private var isReady = false
    private var isStopping = false
    private var pollTimer: Timer?
    private var startedAt = Date()
    private var probeInFlight = false
    private let session: URLSession = {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 2
        cfg.connectionProxyDictionary = [:]
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: cfg)
    }()

    var isRunning: Bool { process?.isRunning ?? false }
    var baseURL: URL { URL(string: "http://\(AppInfo.host):\(port)/")! }

    // MARK: start

    func start() {
        stopPolling()
        isReady = false
        isStopping = false

        guard let exe = Paths.serverExecutable,
              FileManager.default.isExecutableFile(atPath: exe.path) else {
            fail(.missingExecutable(Paths.serverExecutable?.path ?? "Contents/Resources/\(AppInfo.serverRelativePath)"))
            return
        }
        guard let chosen = PortFinder.firstFree(in: AppInfo.portRange) else {
            fail(.noFreePort)
            return
        }
        port = chosen
        logURL = Paths.serverLogFile()

        // stdout + stderr of the server are appended to logs/server-YYYYMMDD.log
        let fd = open(logURL.path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0o644)
        guard fd >= 0 else {
            fail(.launchFailed("günlük dosyası açılamadı (\(logURL.path))"))
            return
        }
        let logHandle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        let stamp = ISO8601DateFormatter().string(from: Date())
        let header = "\n===== \(stamp) Social Empires \(AppInfo.version) launcher (pid \(getpid())): starting server on port \(port) =====\n"
        logHandle.write(header.data(using: .utf8)!)

        var env = ProcessInfo.processInfo.environment
        env["SE_APP_MODE"] = "1"
        env["SE_DATA_DIR"] = Paths.dataDir.path
        env["SE_PORT"] = String(port)
        // the page and the port check use this address; a user server_config.json "ip" (e.g. 0.0.0.0) must not
        // open the server to the network or give the game an address WebKit refuses (bug scan 2026-12-10)
        env["SE_IP"] = AppInfo.host
        env["SE_PARENT_PID"] = String(getpid())
        env["PYTHONUNBUFFERED"] = "1"
        env["SE_APP_VERSION"] = AppInfo.version   // single source: build.sh VERSION -> Info.plist

        let p = Process()
        p.executableURL = exe
        p.currentDirectoryURL = Paths.dataDir
        p.environment = env
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = logHandle
        p.standardError = logHandle
        p.terminationHandler = { [weak self] proc in
            let code = proc.terminationStatus
            let pid = proc.processIdentifier
            DispatchQueue.main.async { self?.processDidExit(pid: pid, code: code) }
        }
        do {
            try p.run()
        } catch {
            fail(.launchFailed(error.localizedDescription))
            return
        }
        process = p
        startedAt = Date()
        NSLog("SocialEmpires: server pid %d on port %d, log %@", p.processIdentifier, port, logURL.path)

        let timer = Timer(timeInterval: AppInfo.healthPollInterval, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.poll() }
        }
        RunLoop.main.add(timer, forMode: .common)
        pollTimer = timer
        poll()
    }

    private func poll() {
        guard !isReady, let p = process, p.isRunning else { return }
        if Date().timeIntervalSince(startedAt) > AppInfo.startupTimeout {
            stopPolling()
            let failedProcess = p
            isStopping = true  // the exit that follows is expected
            stop(process: failedProcess) {}
            fail(.timedOut)
            return
        }
        if probeInFlight { return }
        probeInFlight = true
        let url = baseURL.appendingPathComponent("healthz")
        let expectedPid = p.processIdentifier
        session.dataTask(with: url) { [weak self] data, response, _ in
            let ok = (response as? HTTPURLResponse)?.statusCode == 200
                && String(data: data ?? Data(), encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) == "ok"
            DispatchQueue.main.async {
                guard let self else { return }
                self.probeInFlight = false
                guard ok, !self.isReady, self.process?.processIdentifier == expectedPid,
                      self.process?.isRunning == true else { return }
                self.isReady = true
                self.stopPolling()
                self.onReady?(self.port)
            }
        }.resume()
    }

    private func stopPolling() {
        pollTimer?.invalidate()
        pollTimer = nil
    }

    private func processDidExit(pid: Int32, code: Int32) {
        // ignore stale notifications from a previous server (e.g. after "retry")
        guard let p = process, p.processIdentifier == pid else { return }
        stopPolling()
        process = nil
        if isStopping { return }
        fail(isReady ? .crashed(code) : .exitedDuringStartup(code))
    }

    private func fail(_ failure: Failure) {
        NSLog("SocialEmpires: %@", failure.message)
        onFailure?(failure)
    }

    // MARK: stop

    /// SIGTERM, wait up to `shutdownGrace` seconds (without blocking the UI), then SIGKILL.
    func stop(completion: @escaping () -> Void) {
        stopPolling()
        guard let p = process else { completion(); return }
        isStopping = true
        stop(process: p, completion: completion)
    }

    private func stop(process p: Process, completion: @escaping () -> Void) {
        guard p.isRunning else { completion(); return }
        let pid = p.processIdentifier
        kill(pid, SIGTERM)
        let deadline = Date().addingTimeInterval(AppInfo.shutdownGrace)
        // A run-loop timer in .common modes (not GCD): it also fires while AppKit waits in its
        // modal "terminate later" loop, even if that loop was entered from a main-queue block.
        let timer = Timer(timeInterval: 0.1, repeats: true) { t in
            MainActor.assumeIsolated {
                if !p.isRunning {
                    t.invalidate()
                    completion()
                } else if Date() >= deadline {
                    t.invalidate()
                    NSLog("SocialEmpires: server pid %d ignored SIGTERM, sending SIGKILL", pid)
                    kill(pid, SIGKILL)
                    p.waitUntilExit()
                    completion()
                }
            }
        }
        RunLoop.main.add(timer, forMode: .common)
    }

    /// Blocking variant for the very last moment (applicationWillTerminate / signal handlers).
    func stopSynchronously() {
        stopPolling()
        guard let p = process, p.isRunning else { return }
        isStopping = true
        let pid = p.processIdentifier
        kill(pid, SIGTERM)
        let deadline = Date().addingTimeInterval(AppInfo.shutdownGrace)
        while p.isRunning && Date() < deadline { usleep(50_000) }
        if p.isRunning {
            kill(pid, SIGKILL)
            p.waitUntilExit()
        }
    }
}
