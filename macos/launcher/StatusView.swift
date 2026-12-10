import AppKit

/// Native overlay shown while the server starts ("Yükleniyor…") or when it failed (message + buttons).
@MainActor
final class StatusView: NSView {
    var onOpenLog: (() -> Void)?
    var onRetry: (() -> Void)?
    var onQuit: (() -> Void)?

    private let spinner = NSProgressIndicator()
    private let iconView = NSImageView()
    private let titleLabel = NSTextField(labelWithString: "")
    private let detailLabel = NSTextField(wrappingLabelWithString: "")
    private let buttonRow = NSStackView()

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
        layer?.backgroundColor = NSColor(calibratedRed: 0.11, green: 0.13, blue: 0.17, alpha: 1).cgColor

        iconView.image = NSApp.applicationIconImage
        iconView.imageScaling = .scaleProportionallyUpOrDown
        iconView.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            iconView.widthAnchor.constraint(equalToConstant: 96),
            iconView.heightAnchor.constraint(equalToConstant: 96),
        ])

        spinner.style = .spinning
        spinner.controlSize = .regular
        spinner.isIndeterminate = true
        spinner.appearance = NSAppearance(named: .darkAqua)

        titleLabel.font = .systemFont(ofSize: 20, weight: .semibold)
        titleLabel.textColor = .white
        titleLabel.alignment = .center

        detailLabel.font = .systemFont(ofSize: 13)
        detailLabel.textColor = NSColor(white: 0.78, alpha: 1)
        detailLabel.alignment = .center
        detailLabel.preferredMaxLayoutWidth = 520
        detailLabel.isSelectable = true

        let logButton = NSButton(title: "Günlüğü Aç", target: self, action: #selector(openLogClicked))
        let retryButton = NSButton(title: "Yeniden Dene", target: self, action: #selector(retryClicked))
        retryButton.keyEquivalent = "\r"
        let quitButton = NSButton(title: "Çık", target: self, action: #selector(quitClicked))
        for b in [logButton, retryButton, quitButton] {
            b.bezelStyle = .rounded
            b.appearance = NSAppearance(named: .darkAqua)
        }
        buttonRow.orientation = .horizontal
        buttonRow.spacing = 12
        buttonRow.addArrangedSubview(quitButton)
        buttonRow.addArrangedSubview(logButton)
        buttonRow.addArrangedSubview(retryButton)

        let stack = NSStackView(views: [iconView, titleLabel, spinner, detailLabel, buttonRow])
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 14
        stack.setCustomSpacing(22, after: iconView)
        stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: centerYAnchor),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 560),
            detailLabel.widthAnchor.constraint(lessThanOrEqualToConstant: 520),
        ])
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    func showLoading(_ detail: String = "Oyun sunucusu başlatılıyor…") {
        titleLabel.stringValue = "Yükleniyor…"
        detailLabel.stringValue = detail
        spinner.isHidden = false
        spinner.startAnimation(nil)
        buttonRow.isHidden = true
    }

    func showError(_ title: String, message: String, logPath: String) {
        titleLabel.stringValue = title
        detailLabel.stringValue = message + "\n\nSunucu günlüğü: " + logPath
        spinner.stopAnimation(nil)
        spinner.isHidden = true
        buttonRow.isHidden = false
    }

    @objc private func openLogClicked() { onOpenLog?() }
    @objc private func retryClicked() { onRetry?() }
    @objc private func quitClicked() { onQuit?() }
}
