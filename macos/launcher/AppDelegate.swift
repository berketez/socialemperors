import AppKit
import WebKit

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuItemValidation {
    private let server = ServerController()
    private let instanceLock = InstanceLock()
    private var windowController: MainWindowController!
    private var signalSources: [DispatchSourceSignal] = []
    private var isQuitting = false
    private var httpCacheCleared = false
    private var portWaitingForCache: Int?

    // MARK: lifecycle

    func applicationWillFinishLaunching(_ notification: Notification) {
        // Single instance: if another copy runs, bring it to the front and quit this one.
        let others = NSRunningApplication.runningApplications(withBundleIdentifier: AppInfo.bundleIdentifier)
            .filter { $0.processIdentifier != getpid() }
        if let other = others.first {
            other.activate(options: [.activateAllWindows])
            exit(0)
        }
        do {
            try Paths.ensureDirectories()
        } catch {
            NSLog("SocialEmpires: cannot create data dir: %@", error.localizedDescription)
        }
        // Second guard (same data dir => never two servers writing the same saves).
        if !instanceLock.acquire(at: Paths.lockFile) {
            let alert = NSAlert()
            alert.messageText = "Social Empires zaten çalışıyor"
            alert.informativeText = "Aynı kayıt klasörünü kullanan başka bir Social Empires açık. Önce onu kapatın."
            alert.addButton(withTitle: "Tamam")
            alert.runModal()
            exit(0)
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = buildMainMenu()

        windowController = MainWindowController()
        windowController.onRetry = { [weak self] in self?.restartServer() }
        windowController.onOpenLog = { [weak self] in self?.openServerLog() }
        // closing the window quits, but through applicationShouldTerminate so the game can save first
        // (the window must stay visible meanwhile: a hidden page stops the game's timers)
        windowController.onCloseRequest = { NSApp.terminate(nil) }
        windowController.showWindow(nil)
        windowController.window?.makeKeyAndOrderFront(nil)

        // The server sends the game's files with a day of max-age, and a new build can change a file under the same
        // name (the widescreen client did). Every launch starts from an empty HTTP cache; localStorage (settings) stays.
        // The game page is loaded only after that, even if the server is ready first.
        WKWebsiteDataStore.default().removeData(ofTypes: [WKWebsiteDataTypeDiskCache, WKWebsiteDataTypeMemoryCache],
                                                modifiedSince: .distantPast) { [weak self] in
            MainActor.assumeIsolated {
                guard let self else { return }
                self.httpCacheCleared = true
                if let port = self.portWaitingForCache {
                    self.portWaitingForCache = nil
                    self.windowController.loadGame(port: port)
                }
            }
        }
        server.onReady = { [weak self] port in
            guard let self else { return }
            if self.httpCacheCleared { self.windowController.loadGame(port: port) } else { self.portWaitingForCache = port }
        }
        server.onFailure = { [weak self] failure in
            guard let self, !self.isQuitting else { return }
            self.windowController.showError(failure.message, title: failure.title, logPath: self.server.logURL.path)
        }

        installSignalHandlers()
        server.start()
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if isQuitting { return .terminateCancel }  // a shutdown is already in progress
        isQuitting = true
        guard server.isRunning else { return .terminateNow }

        // The game client sends its queued commands every few seconds. Before stopping the server, let the
        // page show "Kaydediliyor…" and wait as long as it asks (SE_APP.beginSaving -> ms), so the last
        // actions (e.g. a 14-hour nest step started just before quitting) reach the server and the save.
        var finished = false
        let stopServer: () -> Void = { [weak self] in
            guard !finished else { return }
            finished = true
            guard let self else { NSApp.reply(toApplicationShouldTerminate: true); return }
            self.server.stop { NSApp.reply(toApplicationShouldTerminate: true) }
        }
        let js = "(window.SE_APP && SE_APP.beginSaving) ? SE_APP.beginSaving() : 0"
        windowController.webView.evaluateJavaScript(js) { result, _ in
            let ms = (result as? NSNumber)?.doubleValue ?? 0
            Self.runAfter(min(max(ms / 1000.0, 0), AppInfo.maxSaveFlushWait), stopServer)
        }
        // safety net: never hang the quit if the page doesn't answer
        Self.runAfter(AppInfo.maxSaveFlushWait + 2, stopServer)
        return .terminateLater
    }

    /// Run-loop timer in .common modes: fires inside AppKit's "terminate later" loop too (see ServerController.stop).
    private static func runAfter(_ seconds: TimeInterval, _ block: @escaping () -> Void) {
        let timer = Timer(timeInterval: max(seconds, 0.01), repeats: false) { _ in
            MainActor.assumeIsolated { block() }
        }
        RunLoop.main.add(timer, forMode: .common)
    }

    func applicationWillTerminate(_ notification: Notification) {
        server.stopSynchronously()  // no-op if already stopped
    }

    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    /// SIGTERM / SIGINT / SIGHUP to the launcher (e.g. `kill`, logout) -> normal quit, so the server is stopped.
    private func installSignalHandlers() {
        for sig in [SIGTERM, SIGINT, SIGHUP] {
            signal(sig, SIG_IGN)
            let src = DispatchSource.makeSignalSource(signal: sig, queue: .main)
            src.setEventHandler { [weak self] in
                MainActor.assumeIsolated {
                    guard let self else { return }
                    if self.isQuitting {
                        // second signal: stop right now
                        self.server.stopSynchronously()
                        exit(0)
                    }
                    // not directly from this GCD block: terminate() may spin a nested run loop
                    NSApp.perform(#selector(NSApplication.terminate(_:)), with: nil, afterDelay: 0,
                                  inModes: [.common])
                }
            }
            src.resume()
            signalSources.append(src)
        }
    }

    // MARK: actions

    private func restartServer() {
        windowController.showLoading()
        server.stop { [weak self] in self?.server.start() }
    }

    @objc func showAbout(_ sender: Any?) {
        let credits = NSAttributedString(
            string: "Yerel olarak çalışan Social Empires koruma sunucusu (AcidCaos/socialemperors) ve Ruffle Flash emülatörü.\nKayıtlar: \(Paths.dataDir.path)",
            attributes: [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.secondaryLabelColor])
        NSApp.orderFrontStandardAboutPanel(options: [.credits: credits])
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func toggleCheatPanel(_ sender: Any?) {
        windowController.webView.evaluateJavaScript("window.SE_APP && SE_APP.togglePanel()", completionHandler: nil)
    }

    /// ⌘, : the "Uygulama" card of the game page (app_settings.html), also opened by the game's blue gear
    @objc func openAppSettings(_ sender: Any?) {
        windowController.webView.evaluateJavaScript("window.SE_APP && SE_APP.openSettings && SE_APP.openSettings()", completionHandler: nil)
    }

    @objc func reloadGame(_ sender: Any?) {
        let js = "(window.SE_APP && typeof SE_APP.reloadGame === 'function') ? (SE_APP.reloadGame(), true) : false"
        windowController.webView.evaluateJavaScript(js) { [weak self] result, _ in
            MainActor.assumeIsolated {
                if (result as? Bool) != true { self?.windowController.webView.reload() }
            }
        }
    }

    @objc func showEmpireSelection(_ sender: Any?) {
        // on the game page, let it send its last commands first (SE_APP.leave goes on once they are through)
        let js = "(window.SE_APP && typeof SE_APP.leave === 'function') ? (SE_APP.leave('/'), true) : false"
        windowController.webView.evaluateJavaScript(js) { [weak self] result, _ in
            if (result as? Bool) != true { self?.windowController.loadPath("/") }
        }
    }

    @objc func openSaveFolder(_ sender: Any?) {
        let saves = Paths.savesDir
        let target = FileManager.default.fileExists(atPath: saves.path) ? saves : Paths.dataDir
        NSWorkspace.shared.open(target)
    }

    @objc func openServerLog(_ sender: Any? = nil) {
        let log = server.logURL
        if FileManager.default.fileExists(atPath: log.path) {
            // Console.app shows long logs nicely and follows new lines
            let console = URL(fileURLWithPath: "/System/Applications/Utilities/Console.app")
            if FileManager.default.fileExists(atPath: console.path) {
                NSWorkspace.shared.open([log], withApplicationAt: console, configuration: NSWorkspace.OpenConfiguration())
            } else {
                NSWorkspace.shared.open(log)
            }
        } else {
            NSWorkspace.shared.open(Paths.logsDir)
        }
    }

    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        switch menuItem.action {
        case #selector(toggleCheatPanel(_:)), #selector(reloadGame(_:)), #selector(showEmpireSelection(_:)),
             #selector(openAppSettings(_:)):
            return windowController?.isGameVisible ?? false
        default:
            return true
        }
    }

    // MARK: menus

    private func buildMainMenu() -> NSMenu {
        let name = AppInfo.displayName
        let main = NSMenu()

        // App menu
        let appMenu = NSMenu(title: name)
        appMenu.addItem(item("\(name) Hakkında", #selector(showAbout(_:)), ""))
        appMenu.addItem(.separator())
        appMenu.addItem(item("Ayarlar…", #selector(openAppSettings(_:)), ","))
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "\(name)'ı Gizle", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = appMenu.addItem(withTitle: "Diğerlerini Gizle", action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(withTitle: "Tümünü Göster", action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "\(name)'tan Çık", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        addSubmenu(appMenu, to: main)

        // Edit menu (text fields in the cheat panel need copy/paste)
        let edit = NSMenu(title: "Düzen")
        edit.addItem(withTitle: "Geri Al", action: Selector(("undo:")), keyEquivalent: "z")
        let redo = edit.addItem(withTitle: "Yinele", action: Selector(("redo:")), keyEquivalent: "z")
        redo.keyEquivalentModifierMask = [.command, .shift]
        edit.addItem(.separator())
        edit.addItem(withTitle: "Kes", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Kopyala", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Yapıştır", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Tümünü Seç", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        addSubmenu(edit, to: main)

        // Game menu
        let game = NSMenu(title: "Oyun")
        game.addItem(item("Hile Paneli", #selector(toggleCheatPanel(_:)), "k"))
        game.addItem(item("Oyunu Yeniden Yükle", #selector(reloadGame(_:)), "r"))
        game.addItem(item("İmparatorluk Seçimi", #selector(showEmpireSelection(_:)), ""))
        game.addItem(.separator())
        game.addItem(item("Kayıt Klasörünü Aç", #selector(openSaveFolder(_:)), ""))
        game.addItem(item("Sunucu Günlüğünü Aç", #selector(openServerLog(_:)), ""))
        addSubmenu(game, to: main)

        // View menu
        let view = NSMenu(title: "Görünüm")
        let fullScreen = view.addItem(withTitle: "Tam Ekran", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
        fullScreen.keyEquivalentModifierMask = [.command, .control]
        addSubmenu(view, to: main)

        // Window menu
        let window = NSMenu(title: "Pencere")
        window.addItem(withTitle: "Küçült", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        window.addItem(withTitle: "Büyüt/Küçült", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        window.addItem(.separator())
        window.addItem(withTitle: "Kapat", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        addSubmenu(window, to: main)
        NSApp.windowsMenu = window

        return main
    }

    private func item(_ title: String, _ action: Selector, _ key: String) -> NSMenuItem {
        let it = NSMenuItem(title: title, action: action, keyEquivalent: key)
        it.target = self
        return it
    }

    private func addSubmenu(_ menu: NSMenu, to main: NSMenu) {
        let holder = NSMenuItem(title: menu.title, action: nil, keyEquivalent: "")
        holder.submenu = menu
        main.addItem(holder)
    }
}
