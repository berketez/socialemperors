import AppKit
import WebKit

/// Window whose menu shortcuts win over the web content: Ruffle may swallow key events
/// (preventDefault), so ⌘K / ⌘R / ⌘Q … are offered to the main menu first.
final class GameWindow: NSWindow {
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if let menu = NSApp.mainMenu, menu.performKeyEquivalent(with: event) { return true }
        return super.performKeyEquivalent(with: event)
    }
}

/// Messages from the game page: window.webkit.messageHandlers.seApp.postMessage({cmd: "..."}).
/// Weak owner: WKUserContentController keeps its handlers alive. Only the commands in handlePageCommand are understood.
@MainActor
final class PageMessageProxy: NSObject, WKScriptMessageHandler {
    weak var owner: MainWindowController?

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let cmd = body["cmd"] as? String else { return }
        owner?.handlePageCommand(cmd)
    }
}

@MainActor
final class MainWindowController: NSWindowController, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate {
    var onRetry: (() -> Void)?
    var onOpenLog: (() -> Void)?
    /// Set by AppDelegate: closing the window starts the normal quit (with the save wait) instead of closing at once.
    var onCloseRequest: (() -> Void)?

    static let frameName = "SocialEmpiresMainWindow"
    let webView: WKWebView
    private let statusView = StatusView(frame: .zero)
    private var port = 0
    private var hasShownGame = false
    private var contentCrashCount = 0

    init() {
        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []   // game audio without a click
        config.preferences.isElementFullscreenEnabled = true
        config.preferences.javaScriptCanOpenWindowsAutomatically = true  // let window.open reach createWebViewWith
        config.defaultWebpagePreferences.allowsContentJavaScript = true
        config.applicationNameForUserAgent = "SocialEmpiresApp/\(AppInfo.version)"
        config.websiteDataStore = .default()
        // the game's full screen button and the "Uygulama" card (app_play.html SE_APP.toggleFullScreen)
        let pageMessages = PageMessageProxy()
        config.userContentController.add(pageMessages, name: "seApp")

        webView = WKWebView(frame: .zero, configuration: config)
        webView.allowsBackForwardNavigationGestures = false
        webView.allowsMagnification = false
        if #available(macOS 13.3, *) { webView.isInspectable = true }
        webView.underPageBackgroundColor = .black

        let window = GameWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1280, height: 820),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = AppInfo.displayName
        window.contentMinSize = NSSize(width: 820, height: 680)
        window.collectionBehavior.insert(.fullScreenPrimary)
        window.isReleasedWhenClosed = false
        window.tabbingMode = .disallowed
        window.center()
        window.setFrameAutosaveName(Self.frameName)  // remember size/position
        window.setFrameUsingName(Self.frameName)     // restore it if saved before

        super.init(window: window)
        window.delegate = self

        let container = NSView(frame: window.contentLayoutRect)
        container.autoresizingMask = [.width, .height]
        webView.frame = container.bounds
        webView.autoresizingMask = [.width, .height]
        webView.isHidden = true
        statusView.frame = container.bounds
        statusView.autoresizingMask = [.width, .height]
        container.addSubview(webView)
        container.addSubview(statusView)
        window.contentView = container

        webView.navigationDelegate = self
        webView.uiDelegate = self
        pageMessages.owner = self

        statusView.onRetry = { [weak self] in self?.onRetry?() }
        statusView.onOpenLog = { [weak self] in self?.onOpenLog?() }
        statusView.onQuit = { NSApp.terminate(nil) }
        statusView.showLoading()
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    // MARK: states

    func showLoading() {
        statusView.showLoading()
        statusView.isHidden = false
        webView.isHidden = true
    }

    func showError(_ message: String, title: String = "Oyun başlatılamadı", logPath: String) {
        statusView.showError(title, message: message, logPath: logPath)
        statusView.isHidden = false
        webView.isHidden = true
        hasShownGame = false
        window?.makeFirstResponder(nil)
    }

    func loadGame(port: Int) {
        self.port = port
        hasShownGame = false
        contentCrashCount = 0
        statusView.showLoading("Oyun açılıyor…")
        loadPath("/")
    }

    func loadPath(_ path: String) {
        guard port != 0, let url = URL(string: "http://\(AppInfo.host):\(port)\(path)") else { return }
        webView.load(URLRequest(url: url))
    }

    /// Commands the game page sends through PageMessageProxy.
    func handlePageCommand(_ cmd: String) {
        switch cmd {
        case "toggleFullScreen":
            window?.toggleFullScreen(nil)
        case "ping":	// bridge check for tests: same path as toggleFullScreen, without taking over the screen
            NSLog("SocialEmpires: page bridge ok")
        default:
            break
        }
    }

    var isGameVisible: Bool { hasShownGame && !webView.isHidden }

    private func revealWebView() {
        guard !hasShownGame else { return }
        hasShownGame = true
        webView.isHidden = false
        statusView.isHidden = true
        window?.makeFirstResponder(webView)
    }

    // MARK: URL policy

    private enum Destination { case inApp, browser, blocked }

    private func destination(of url: URL) -> Destination {
        let scheme = (url.scheme ?? "").lowercased()
        switch scheme {
        case "about", "blob", "data", "javascript":
            return .inApp
        case "http", "https":
            let host = (url.host ?? "").lowercased()
            let urlPort = url.port ?? (scheme == "https" ? 443 : 80)
            if (host == AppInfo.host || host == "localhost") && urlPort == port { return .inApp }
            return .browser
        case "mailto":
            return .browser
        default:
            return .blocked
        }
    }

    // MARK: WKNavigationDelegate

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if let request = onCloseRequest {
            request()          // the window stays open (and the game running) until the save wait is over
            return false
        }
        return true
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { decisionHandler(.allow); return }
        switch destination(of: url) {
        case .inApp:
            decisionHandler(.allow)
        case .browser:
            // open in the browser only for top-level / user-initiated navigations,
            // never for an external iframe that loads by itself
            let isMainFrame = navigationAction.targetFrame?.isMainFrame ?? true
            if isMainFrame || navigationAction.navigationType == .linkActivated {
                NSWorkspace.shared.open(url)
            }
            decisionHandler(.cancel)
        case .blocked:
            decisionHandler(.cancel)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        revealWebView()
        // test hook: SE_APP_TEST_AUTOLOGIN=<userid> enters that empire from the title page (no clicks needed)
        if let uid = ProcessInfo.processInfo.environment["SE_APP_TEST_AUTOLOGIN"], !uid.isEmpty,
           webView.url?.path == "/" {
            let quoted = uid.replacingOccurrences(of: "\\", with: "").replacingOccurrences(of: "\"", with: "")
            webView.evaluateJavaScript("var b=document.querySelector('button.save[data-userid=\"\(quoted)\"]'); if(b){b.click();}", completionHandler: nil)
        }
        // test hook: SE_APP_TEST_EVAL=<js> runs on the game page once it has loaded (drives SE_APP from a test)
        if let js = ProcessInfo.processInfo.environment["SE_APP_TEST_EVAL"], !js.isEmpty,
           webView.url?.path.hasPrefix("/play") == true {
            webView.evaluateJavaScript(js, completionHandler: nil)
        }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        handleLoadError(error)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        handleLoadError(error)
    }

    private func handleLoadError(_ error: Error) {
        let nsError = error as NSError
        // cancelled navigations (e.g. external links we redirected to the browser) are not errors
        if nsError.domain == NSURLErrorDomain && nsError.code == NSURLErrorCancelled { return }
        if nsError.domain == "WebKitErrorDomain" && nsError.code == 102 { return }  // frame load interrupted
        NSLog("SocialEmpires: page load failed: %@", nsError)
        if !hasShownGame {
            showError("Oyun sayfası yüklenemedi: \(nsError.localizedDescription)", logPath: Paths.serverLogFile().path)
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        // the WebKit content process crashed (e.g. out of memory): reload once, then show an error
        contentCrashCount += 1
        NSLog("SocialEmpires: web content process terminated (%d)", contentCrashCount)
        if contentCrashCount <= 2 {
            webView.reload()
        } else {
            showError("Oyun penceresinin içeriği tekrar tekrar çöktü.", logPath: Paths.serverLogFile().path)
        }
    }

    // MARK: WKUIDelegate

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        // target=_blank / window.open that the page did not handle itself
        if let url = navigationAction.request.url, !url.absoluteString.isEmpty, url.absoluteString != "about:blank" {
            switch destination(of: url) {
            case .inApp: webView.load(navigationAction.request)
            case .browser: NSWorkspace.shared.open(url)
            case .blocked: break
            }
        }
        return nil
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable () -> Void) {
        let alert = makeAlert(message)
        alert.addButton(withTitle: "Tamam")
        present(alert) { _ in completionHandler() }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable (Bool) -> Void) {
        let alert = makeAlert(message)
        alert.addButton(withTitle: "Tamam")
        alert.addButton(withTitle: "Vazgeç")
        present(alert) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable (String?) -> Void) {
        let alert = makeAlert(prompt)
        alert.addButton(withTitle: "Tamam")
        alert.addButton(withTitle: "Vazgeç")
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
        field.stringValue = defaultText ?? ""
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        present(alert) { completionHandler($0 == .alertFirstButtonReturn ? field.stringValue : nil) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        if let window {
            panel.beginSheetModal(for: window) { completionHandler($0 == .OK ? panel.urls : nil) }
        } else {
            completionHandler(panel.runModal() == .OK ? panel.urls : nil)
        }
    }

    private func makeAlert(_ text: String) -> NSAlert {
        let alert = NSAlert()
        alert.messageText = AppInfo.displayName
        alert.informativeText = text
        alert.alertStyle = .informational
        return alert
    }

    private func present(_ alert: NSAlert, completion: @escaping (NSApplication.ModalResponse) -> Void) {
        if let window, window.attachedSheet == nil, window.isVisible {
            alert.beginSheetModal(for: window, completionHandler: completion)
        } else {
            completion(alert.runModal())
        }
    }
}
