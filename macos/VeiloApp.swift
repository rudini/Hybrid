import Cocoa
import WebKit

/// Native macOS wrapper for Veilo (command and package are still `veilo`): runs `veilo --ui --no-open` in the background and renders
/// its local UI (`veilo/ui.html`) inside a native WKWebView window.
/// The wrapper's own text in the system language: German (the source), French or Italian; every other language gets English.
func L(_ de: String, _ en: String, _ fr: String, _ it: String) -> String {
    let lang = Locale.preferredLanguages.first?.lowercased() ?? "en"
    if lang.hasPrefix("de") { return de }
    if lang.hasPrefix("fr") { return fr }
    if lang.hasPrefix("it") { return it }
    return en
}

/// Title-bar behaviour for the transparent title bar: drag moves the window, a double click zooms it.
final class DragStrip: NSView {
    override func mouseDown(with event: NSEvent) {
        if event.clickCount == 2 {
            window?.performZoom(nil)
        } else {
            window?.performDrag(with: event)
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, NSWindowDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var backendProcess: Process?
    private var backendURL: URL?
    private var backendPort: Int?
    private var stderrPipe: Pipe?
    private var startupLogs: [String] = []
    private var isShuttingDown = false
    private var launchGeneration = 0
    private var pendingDirs: [String] = []  // folders dropped on the Dock icon before the backend was ready

    // MARK: - App Lifecycle

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupMenus()
        setupWindow()
        showLoadingScreen(status: L("Veilo startet …", "Veilo is starting …", "Veilo démarre …", "Veilo si avvia …"))
        startBackend()
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        let folders = urls.filter { $0.hasDirectoryPath }.map { $0.path }
        guard !folders.isEmpty else { return }
        if let url = backendURL {
            connectFoldersAtRuntime(folders, backendURL: url)
        } else {
            // Never as --dir: the backend trusts launch folders unchecked, and a dropped home folder would be connected.
            pendingDirs.append(contentsOf: folders)
        }
    }

    private func connectFoldersAtRuntime(_ folders: [String], backendURL: URL) {
        guard var comps = URLComponents(url: backendURL, resolvingAgainstBaseURL: false) else { return }
        comps.path = "/folders"
        guard let postURL = comps.url else { return }
        var failures: [String] = []
        func sendNext(_ idx: Int) {
            if idx >= folders.count {
                DispatchQueue.main.async { [weak self] in
                    guard let self = self else { return }
                    self.window.makeKeyAndOrderFront(nil)
                    self.webView.evaluateJavaScript("if (typeof loadFolders === 'function') loadFolders(); if (typeof loadInfo === 'function') loadInfo();")
                    guard !failures.isEmpty else { return }
                    let alert = NSAlert()
                    alert.messageText = L("Ordner konnte nicht verbunden werden", "Could not connect folder", "Impossible de connecter le dossier", "Impossibile collegare la cartella")
                    alert.informativeText = failures.joined(separator: "\n")
                    alert.beginSheetModal(for: self.window)
                }
                return
            }
            var req = URLRequest(url: postURL)
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try? JSONSerialization.data(withJSONObject: ["path": folders[idx], "connect": true, "lang": L("de", "en", "fr", "it")])
            URLSession.shared.dataTask(with: req) { data, response, _ in
                let status = (response as? HTTPURLResponse)?.statusCode ?? 0
                if !(200..<300).contains(status) {
                    let said = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }?["error"] as? String
                    let reason = said ?? L("Der Ordner konnte nicht verbunden werden.", "The folder could not be connected.", "Le dossier n’a pas pu être connecté.", "Non è stato possibile collegare la cartella.")
                    failures.append("\(URL(fileURLWithPath: folders[idx]).lastPathComponent): \(reason)")
                }
                sendNext(idx + 1)
            }.resume()
        }
        sendNext(0)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag {
            window.makeKeyAndOrderFront(nil)
        }
        return true
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return false
    }

    func applicationWillTerminate(_ notification: Notification) {
        isShuttingDown = true
        stopBackend()
    }

    // MARK: - Window & Menu Bar

    private func setupWindow() {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let devExtras = ProcessInfo.processInfo.environment["VEILO_DEBUG"] == "1"
            || UserDefaults.standard.bool(forKey: "DeveloperExtras")
        config.preferences.setValue(devExtras, forKey: "developerExtrasEnabled")
        let contentController = WKUserContentController()
        contentController.add(RetryHandler { [weak self] in self?.restartBackend() }, name: "veiloRetry")
        contentController.add(SaveHandler { [weak self] filename, text in
            guard let self = self else { return }
            let panel = NSSavePanel()
            panel.nameFieldStringValue = filename
            panel.beginSheetModal(for: self.window) { resp in
                if resp == .OK, let url = panel.url {
                    do {
                        try text.write(to: url, atomically: true, encoding: .utf8)
                    } catch {
                        NSAlert(error: error).beginSheetModal(for: self.window)
                    }
                }
            }
        }, name: "veiloSave")
        // The page runs under a transparent title bar; this class lets its CSS keep the traffic lights free.
        contentController.addUserScript(WKUserScript(
            source: "document.documentElement.classList.add('macapp')",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        config.userContentController = contentController

        webView = WKWebView(frame: .zero, configuration: config)
        webView.uiDelegate = self
        webView.navigationDelegate = self
        webView.allowsBackForwardNavigationGestures = false

        let frame = NSRect(x: 0, y: 0, width: 1280, height: 860)
        window = NSWindow(
            contentRect: frame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        window.title = "Veilo"
        window.titleVisibility = .hidden            // the page shows the name; the sidebar runs to the top edge
        window.titlebarAppearsTransparent = true
        window.minSize = NSSize(width: 900, height: 600)  // above the page's 860px single-column breakpoint
        window.center()
        window.setFrameAutosaveName("VeiloMainWindow")
        window.contentView = webView
        // The web view fills the window and takes every click, also where the title bar used to be:
        // a clear strip on top of it gives the window back its handle.
        let strip = DragStrip()
        strip.translatesAutoresizingMaskIntoConstraints = false
        webView.addSubview(strip)
        NSLayoutConstraint.activate([
            strip.topAnchor.constraint(equalTo: webView.topAnchor),
            strip.leadingAnchor.constraint(equalTo: webView.leadingAnchor),
            strip.trailingAnchor.constraint(equalTo: webView.trailingAnchor),
            strip.heightAnchor.constraint(equalToConstant: 28),  // the page keeps this much free (.macapp in ui.html)
        ])
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func setupMenus() {
        let mainMenu = NSMenu()

        // App menu
        let appMenuItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: L("Über Veilo", "About Veilo", "À propos de Veilo", "Informazioni su Veilo"), action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: L("Einstellungen …", "Settings …", "Réglages …", "Impostazioni …"), action: #selector(openSettings), keyEquivalent: ",")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: L("Neu laden", "Reload", "Recharger", "Ricarica"), action: #selector(reloadPage), keyEquivalent: "r")
        appMenu.addItem(withTitle: L("Backend neu starten", "Restart Backend", "Redémarrer le backend", "Riavvia il backend"), action: #selector(restartBackend), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: L("Veilo ausblenden", "Hide Veilo", "Masquer Veilo", "Nascondi Veilo"), action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = appMenu.addItem(withTitle: L("Andere ausblenden", "Hide Others", "Masquer les autres", "Nascondi altre"), action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(withTitle: L("Alle einblenden", "Show All", "Tout afficher", "Mostra tutte"), action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: L("Veilo beenden", "Quit Veilo", "Quitter Veilo", "Esci da Veilo"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu
        mainMenu.addItem(appMenuItem)

        // Edit menu (enables Cmd+C/V/X/A/Z inside WKWebView)
        let editMenuItem = NSMenuItem()
        let editMenu = NSMenu(title: L("Bearbeiten", "Edit", "Édition", "Composizione"))
        editMenu.addItem(withTitle: L("Widerrufen", "Undo", "Annuler", "Annulla"), action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: L("Wiederholen", "Redo", "Rétablir", "Ripeti"), action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: L("Ausschneiden", "Cut", "Couper", "Taglia"), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: L("Kopieren", "Copy", "Copier", "Copia"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: L("Einsetzen", "Paste", "Coller", "Incolla"), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: L("Alles auswählen", "Select All", "Tout sélectionner", "Seleziona tutto"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu
        mainMenu.addItem(editMenuItem)

        // View menu (zoom)
        let viewMenuItem = NSMenuItem()
        let viewMenu = NSMenu(title: L("Darstellung", "View", "Présentation", "Vista"))
        viewMenu.addItem(withTitle: L("Vergrössern", "Zoom In", "Agrandir", "Ingrandisci"), action: #selector(zoomIn), keyEquivalent: "+")
        viewMenu.addItem(withTitle: L("Verkleinern", "Zoom Out", "Réduire", "Riduci"), action: #selector(zoomOut), keyEquivalent: "-")
        viewMenu.addItem(withTitle: L("Originalgrösse", "Actual Size", "Taille réelle", "Dimensioni reali"), action: #selector(zoomReset), keyEquivalent: "0")
        viewMenuItem.submenu = viewMenu
        mainMenu.addItem(viewMenuItem)

        // Window menu
        let windowMenuItem = NSMenuItem()
        let windowMenu = NSMenu(title: L("Fenster", "Window", "Fenêtre", "Finestra"))
        windowMenu.addItem(withTitle: L("Schliessen", "Close", "Fermer", "Chiudi"), action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windowMenu.addItem(withTitle: L("Im Dock ablegen", "Minimize", "Placer dans le Dock", "Contrai"), action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: L("Zoomen", "Zoom", "Réduire/agrandir", "Ridimensiona"), action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        windowMenuItem.submenu = windowMenu
        mainMenu.addItem(windowMenuItem)

        NSApp.mainMenu = mainMenu
        NSApp.windowsMenu = windowMenu
    }

    @objc private func openSettings() {
        // The page locks its settings buttons while a question runs: say so instead of doing nothing.
        webView.evaluateJavaScript("(() => { const b = document.querySelector('[data-settings]:not(:disabled)'); b?.click(); return !!b; })()") { opened, _ in
            if opened as? Bool != true { NSSound.beep() }
        }
    }

    @objc private func reloadPage() {
        if let url = backendURL {
            webView.load(URLRequest(url: url))
        }
    }

    @objc private func restartBackend() {
        stopBackend()
        backendURL = nil
        backendPort = nil
        startupLogs.removeAll()
        showLoadingScreen(status: L("Veilo startet neu …", "Veilo is restarting …", "Veilo redémarre …", "Veilo si riavvia …"))
        startBackend()
    }

    @objc private func zoomIn() { webView.pageZoom = min(webView.pageZoom + 0.1, 2.0) }
    @objc private func zoomOut() { webView.pageZoom = max(webView.pageZoom - 0.1, 0.7) }
    @objc private func zoomReset() { webView.pageZoom = 1.0 }

    // MARK: - Backend Launcher

    private func resolveShellPath() -> String {
        let fallbackExtras = [
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "\(NSHomeDirectory())/.local/bin",
            "\(NSHomeDirectory())/.cargo/bin",
            "/usr/bin",
            "/bin",
            "/usr/sbin",
            "/sbin",
        ]
        let rawShell = ProcessInfo.processInfo.environment["SHELL"] ?? "/bin/zsh"
        let shellName = URL(fileURLWithPath: rawShell).lastPathComponent
        let p = Process()
        if shellName == "fish" {
            p.executableURL = URL(fileURLWithPath: rawShell)
            p.arguments = ["-l", "-c", "string join : $PATH"]
        } else if shellName == "zsh" || shellName == "bash" || shellName == "sh" {
            p.executableURL = URL(fileURLWithPath: rawShell)
            p.arguments = ["-l", "-c", "printf %s \"$PATH\""]
        } else {
            p.executableURL = URL(fileURLWithPath: "/bin/zsh")
            p.arguments = ["-l", "-c", "printf %s \"$PATH\""]
        }
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = FileHandle.nullDevice
        var discovered = ""
        do {
            try p.run()
            var outputData = Data()
            let group = DispatchGroup()
            group.enter()
            DispatchQueue.global().async {
                outputData = pipe.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                group.leave()
            }
            if group.wait(timeout: .now() + 2.0) == .success {
                discovered = String(data: outputData, encoding: .utf8) ?? ""
            } else {
                p.terminate()
            }
        } catch {}

        var parts = discovered.split(separator: ":").map(String.init)
        for item in fallbackExtras where !parts.contains(item) {
            parts.append(item)
        }
        return parts.joined(separator: ":")
    }

    /// A development checkout is only used when the file belongs to this user (or root) and no folder on its way
    /// can be written by other users: a build folder under /private/tmp could be recreated by another account.
    private func isTrustedPath(_ url: URL) -> Bool {
        let fm = FileManager.default
        let me = NSNumber(value: getuid())
        var path = url.resolvingSymlinksInPath().path
        while true {
            guard let attrs = try? fm.attributesOfItem(atPath: path),
                  let owner = attrs[.ownerAccountID] as? NSNumber,
                  let perms = attrs[.posixPermissions] as? NSNumber else { return false }
            if owner != me && owner.intValue != 0 { return false }
            if perms.intValue & 0o022 != 0 { return false }  // group- or world-writable
            if path == "/" { return true }
            path = (path as NSString).deletingLastPathComponent
            if path.isEmpty { return false }
        }
    }

    private func findVeiloExecutable(in pathEnv: String) -> URL? {
        let fm = FileManager.default
        if let bundled = Bundle.main.resourceURL?.appendingPathComponent("venv/bin/veilo"),
           fm.isExecutableFile(atPath: bundled.path) {
            return bundled
        }
        if let projectDir = Bundle.main.object(forInfoDictionaryKey: "VeiloProjectDir") as? String,
           !projectDir.isEmpty {
            let candidate = URL(fileURLWithPath: projectDir).appendingPathComponent(".venv/bin/veilo")
            if fm.isExecutableFile(atPath: candidate.path), isTrustedPath(candidate) {
                return candidate
            }
        }
        for dir in pathEnv.split(separator: ":") {
            let candidate = URL(fileURLWithPath: String(dir)).appendingPathComponent("veilo")
            if fm.isExecutableFile(atPath: candidate.path) {
                return candidate
            }
        }
        return nil
    }

    private func startBackend() {
        launchGeneration += 1
        let gen = launchGeneration
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let shellPath = self.resolveShellPath()
            let exe = self.findVeiloExecutable(in: shellPath)
            DispatchQueue.main.async { [weak self] in
                guard let self = self, !self.isShuttingDown, gen == self.launchGeneration else { return }
                guard let exe = exe else {
                    self.showErrorScreen(
                        title: L("Veilo-Backend nicht gefunden", "Veilo backend not found", "Backend de Veilo introuvable", "Backend di Veilo non trovato"),
                        detail: L("Die Hintergrund-Komponente von Veilo wurde nicht gefunden. Bitte installieren Sie Veilo erneut oder prüfen Sie die Installation.",
                                  "The background component of Veilo was not found. Please reinstall Veilo or check the installation.",
                                  "Le composant d’arrière-plan de Veilo est introuvable. Veuillez réinstaller Veilo ou vérifier l’installation.",
                                  "Il componente in background di Veilo non è stato trovato. Reinstalli Veilo o verifichi l’installazione.")
                    )
                    return
                }

                let proc = Process()
                proc.executableURL = exe
                proc.arguments = ["--ui", "--no-open", "--no-cwd", "--exit-with-parent"]  // no folder is connected until the user picks one

                let docs = URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Documents")
                if FileManager.default.fileExists(atPath: docs.path) {
                    proc.currentDirectoryURL = docs
                }

                var env = ProcessInfo.processInfo.environment
                env["PATH"] = shellPath
                env["PYTHONUNBUFFERED"] = "1"
                env["VEILO_LOG_LANG"] = L("de", "en", "fr", "it")  // the start screen shows these lines
                proc.environment = env

                let errPipe = Pipe()
                proc.standardOutput = FileHandle.nullDevice
                proc.standardError = errPipe
                self.stderrPipe = errPipe

                var buffer = Data()
                errPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
                    guard let self = self else { return }
                    let chunk = handle.availableData
                    if chunk.isEmpty {
                        if !buffer.isEmpty, let line = String(data: buffer, encoding: .utf8) {
                            buffer.removeAll()
                            DispatchQueue.main.async {
                                guard gen == self.launchGeneration else { return }
                                self.handleBackendLine(line)
                            }
                        }
                        handle.readabilityHandler = nil
                        return
                    }
                    buffer.append(chunk)
                    while let nl = buffer.firstIndex(of: UInt8(ascii: "\n")) {
                        let lineData = buffer.subdata(in: 0..<nl)
                        buffer.removeSubrange(0...nl)
                        if let line = String(data: lineData, encoding: .utf8) {
                            DispatchQueue.main.async {
                                guard gen == self.launchGeneration else { return }
                                self.handleBackendLine(line)
                            }
                        }
                    }
                }

                proc.terminationHandler = { [weak self] terminated in
                    DispatchQueue.main.async {
                        guard let self = self, !self.isShuttingDown, self.backendProcess === terminated else { return }
                        let tail = (["Code \(terminated.terminationStatus)"] + self.startupLogs.suffix(12)).joined(separator: "\n")
                        if self.backendURL == nil {
                            self.showErrorScreen(
                                title: L("Veilo konnte nicht gestartet werden", "Veilo could not start", "Veilo n’a pas pu démarrer", "Non è stato possibile avviare Veilo"),
                                detail: L("Die Hintergrund-Komponente konnte nicht gestartet werden.", "The background component could not start.", "Le composant d’arrière-plan n’a pas pu démarrer.", "Non è stato possibile avviare il componente in background."),
                                technical: tail
                            )
                        } else {
                            self.backendURL = nil
                            self.backendPort = nil
                            self.showErrorScreen(
                                title: L("Die Hintergrund-Komponente wurde beendet.", "The background component has stopped.", "Le composant d’arrière-plan s’est arrêté.", "Il componente in background si è arrestato."),
                                detail: L("Klicken Sie auf «Erneut versuchen», um Veilo neu zu starten.", "Click “Try again” to restart Veilo.", "Cliquez sur «\u{00A0}Réessayer\u{00A0}» pour redémarrer Veilo.", "Clicchi su «Riprova» per riavviare Veilo."),
                                technical: tail
                            )
                        }
                    }
                }

                do {
                    self.backendProcess = proc
                    try proc.run()
                } catch {
                    self.backendProcess = nil
                    self.showErrorScreen(title: L("Start fehlgeschlagen", "Start failed", "Échec du démarrage", "Avvio non riuscito"), detail: error.localizedDescription)
                }
            }
        }
    }

    private func handleBackendLine(_ raw: String) {
        let line = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !line.isEmpty else { return }
        startupLogs.append(line)
        if startupLogs.count > 100 { startupLogs.removeFirst() }

        // Later log lines echo text from documents and models: only the backend's own first announcement
        // counts, and only for a page on this Mac. Anything else could steer the window to a foreign server.
        if backendURL == nil, line.hasPrefix("veilo UI: ") {
            let urlStr = String(line.dropFirst("veilo UI: ".count)).trimmingCharacters(in: .whitespaces)
            if let url = URL(string: urlStr), url.scheme == "http", url.host == "127.0.0.1", url.port != nil {
                self.backendURL = url
                self.backendPort = url.port
                self.webView.load(URLRequest(url: url))
                if !self.pendingDirs.isEmpty {
                    let dirs = self.pendingDirs
                    self.pendingDirs.removeAll()  // handed over once: a restart must not reconnect what the user disconnected
                    self.connectFoldersAtRuntime(dirs, backendURL: url)
                }
                return
            }
        }

        if backendURL == nil, line.hasPrefix("veilo progress: ") {
            let parts = line.dropFirst("veilo progress: ".count).split(separator: " ").map(String.init)
            if parts.first == "load" {
                self.updateLoadingProgress(percent: nil, text: L("Prüfmodell wird geladen …", "Loading the checking model …", "Chargement du modèle de contrôle…", "Caricamento del modello di controllo…"))
            } else if parts.count == 3, let pct = Int(parts[0]), let done = Double(parts[1]), let total = Double(parts[2]) {
                let p = max(0, min(100, pct))
                let d = String(format: "%.1f", done), t = String(format: "%.1f", total)
                self.updateLoadingProgress(percent: p, text: L("Prüfmodell wird heruntergeladen … \(p) % (\(d) von \(t) GB)",
                                                              "Downloading the checking model … \(p) % (\(d) of \(t) GB)",
                                                              "Téléchargement du modèle de contrôle… \(p) % (\(d) sur \(t) GB)",
                                                              "Download del modello di controllo… \(p) % (\(d) di \(t) GB)"))
            }
            return
        }

        if backendURL == nil {
            self.updateLoadingStatus(line)
        }
    }

    private func stopBackend() {
        launchGeneration += 1
        stderrPipe?.fileHandleForReading.readabilityHandler = nil
        if let proc = backendProcess {
            proc.terminationHandler = nil
            if proc.isRunning {
                proc.terminate()
                let deadline = Date().addingTimeInterval(5.0)  // the backend stops its cloud CLI (up to 1.5 s) and removes uploads first
                while proc.isRunning && Date() < deadline {
                    Thread.sleep(forTimeInterval: 0.05)
                }
                if proc.isRunning {
                    kill(proc.processIdentifier, SIGKILL)
                }
            }
        }
        backendProcess = nil
    }

    // MARK: - Loading & Error Views

    private func showLoadingScreen(status: String) {
        let safe = escapeHTML(status)
        let html = """
        <!doctype html>
        <html lang="\(L("de", "en", "fr", "it"))"><head><meta charset="utf-8"><style>
          :root { color-scheme: light dark; --bg: #fff; --text: #000; --muted: #5C5C5C; --safe: #0A6B3C; }
          @media (prefers-color-scheme: dark) { :root { --bg: #121212; --text: #fff; --muted: #A8A8A8; --safe: #5FD497; } }
          body { margin: 0; height: 100vh; display: grid; place-items: center; background: var(--bg); color: var(--text);
                 font: 17px/1.5 "Helvetica Neue", Helvetica, Arial, sans-serif; -webkit-font-smoothing: antialiased; }
          .box { text-align: center; max-width: 460px; padding: 32px; }
          .brand { font-size: 30px; font-weight: 700; letter-spacing: -.03em; margin-bottom: 14px; }
          .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: var(--safe);
                 margin-right: 8px; animation: pulse 1.2s ease-in-out infinite; vertical-align: middle; }
          .status { color: var(--muted); font-size: 15px; }
          #live { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
          .hint { color: var(--muted); font-size: 13px; margin-top: 14px; visibility: hidden; opacity: 0; animation: show .6s 8s forwards; }
          .bar { width: 280px; height: 6px; margin: 16px auto 0; border-radius: 3px; overflow: hidden;
                 background: color-mix(in srgb, var(--muted) 25%, transparent); }
          .bar[hidden] { display: none; }
          .fill { height: 100%; width: 0; border-radius: 3px; background: var(--safe); transition: width .4s ease; }
          .bar.busy .fill { width: 30%; animation: slide 1.4s ease-in-out infinite; }
          @keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(340%); } }
          @media (prefers-reduced-motion: reduce) { .bar.busy .fill { animation: none; width: 100%; opacity: .5; } .fill { transition: none; } .dot { animation: none; } }
          @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: .25; } }
          @keyframes show { to { visibility: visible; opacity: 1; } }
        </style></head><body>
          <div class="box">
            <svg width="64" height="56" viewBox="0 0 30 26" style="margin-bottom:10px" aria-hidden="true">
              <rect x="3" y="3" width="24" height="16" rx="4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
              <circle cx="11.5" cy="11" r="1.9" fill="currentColor"/>
              <circle cx="18.5" cy="11" r="1.9" fill="currentColor"/>
              <path d="M7 23.5h16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
            </svg>
            <div class="brand">Veilo</div>
            <div class="status"><span class="dot"></span><span id="st">\(safe)</span></div>
            <div id="live" role="status"></div>
            <div class="bar" id="bar" role="progressbar" aria-label="\(L("Prüfmodell", "Checking model", "Modèle de contrôle", "Modello di controllo"))" aria-valuemin="0" aria-valuemax="100" hidden><div class="fill" id="fill"></div></div>
            <div class="hint">\(L("Beim ersten Start lädt Veilo das Prüfmodell (ca. 1.2 GB) herunter. Das kann einige Minuten dauern und passiert nur einmal.",
                                  "On first start Veilo downloads the checking model (about 1.2 GB). This can take a few minutes and happens only once.",
                                  "Au premier démarrage, Veilo télécharge le modèle de contrôle (environ 1.2 GB). Cela peut prendre quelques minutes et n’a lieu qu’une seule fois.",
                                  "Al primo avvio Veilo scarica il modello di controllo (circa 1.2 GB). Può richiedere alcuni minuti e succede una sola volta."))</div>
          </div>
        </body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    /// A percentage draws the bar to that point; nil shows it as busy (the model is being read into memory).
    private func updateLoadingProgress(percent: Int?, text: String) {
        let pct = percent.map(String.init) ?? "null"
        let js = """
        (function () {
          var st = document.getElementById('st'), bar = document.getElementById('bar'), fill = document.getElementById('fill');
          if (!st || !bar || !fill) return;
          var p = \(pct);
          st.textContent = \(jsonString(text));
          var live = document.getElementById('live'), step = p === null ? 'load' : String(Math.floor(p / 10));
          if (live && live.dataset.step !== step) { live.dataset.step = step; live.textContent = st.textContent; }  // VoiceOver: every tenth, not every figure
          bar.hidden = false;
          bar.classList.toggle('busy', p === null);
          if (p === null) { bar.removeAttribute('aria-valuenow'); fill.style.width = ''; }
          else { bar.setAttribute('aria-valuenow', String(p)); fill.style.width = p + '%'; }
        })();
        """
        webView.evaluateJavaScript(js, completionHandler: nil)
    }

    private func updateLoadingStatus(_ status: String) {
        let js = "for (const id of ['st', 'live']) if (document.getElementById(id)) document.getElementById(id).textContent = \(jsonString(status));"
        webView.evaluateJavaScript(js, completionHandler: nil)
    }

    private func showErrorScreen(title: String, detail: String, technical: String = "") {
        let tech = technical.isEmpty ? "" : "<div class=\"tech\">\(L("Technische Details", "Technical details", "Détails techniques", "Dettagli tecnici"))</div><pre>\(escapeHTML(technical))</pre>"
        let html = """
        <!doctype html>
        <html lang="\(L("de", "en", "fr", "it"))"><head><meta charset="utf-8"><style>
          :root { color-scheme: light dark; --bg: #fff; --text: #000; --muted: #5C5C5C; --line: rgba(0,0,0,.14); --warn: #C22A12; }
          @media (prefers-color-scheme: dark) { :root { --bg: #121212; --text: #fff; --muted: #A8A8A8; --line: rgba(255,255,255,.14); --warn: #FF9478; } }
          body { margin: 0; height: 100vh; display: grid; place-items: center; background: var(--bg); color: var(--text);
                 font: 16px/1.5 "Helvetica Neue", Helvetica, Arial, sans-serif; }
          .box { max-width: 640px; padding: 32px; }
          h1 { margin: 0 0 12px; font-size: 22px; color: var(--warn); }
          p { margin: 0 0 20px; }
          .tech { margin: 0 0 6px; color: var(--muted); font-size: 13px; }
          pre { margin: 0 0 20px; padding: 12px; border: 1px solid var(--line); border-radius: 8px; color: var(--muted);
                font: 12px/1.45 ui-monospace, "SF Mono", Menlo, monospace; white-space: pre-wrap; overflow-wrap: anywhere; }
          button { padding: 10px 20px; border: 0; border-radius: 6px; background: var(--text); color: var(--bg);
                   font: 600 15px "Helvetica Neue", sans-serif; cursor: pointer; }
        </style></head><body>
          <div class="box">
            <h1>\(escapeHTML(title))</h1>
            <p>\(escapeHTML(detail))</p>
            \(tech)
            <button onclick="window.webkit.messageHandlers.veiloRetry.postMessage(null)">\(L("Erneut versuchen", "Try again", "Réessayer", "Riprova"))</button>
          </div>
        </body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    private func escapeHTML(_ s: String) -> String {
        s.replacingOccurrences(of: "&", with: "&amp;")
         .replacingOccurrences(of: "<", with: "&lt;")
         .replacingOccurrences(of: ">", with: "&gt;")
         .replacingOccurrences(of: "\"", with: "&quot;")
    }

    private func jsonString(_ s: String) -> String {
        if let data = try? JSONSerialization.data(withJSONObject: [s]),
           let arr = String(data: data, encoding: .utf8), arr.count >= 2 {
            return String(arr.dropFirst().dropLast())
        }
        return "\"\""
    }

    // MARK: - WKUIDelegate (file upload picker, target="_blank", alerts)

    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.canChooseFiles = true
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }

    func webView(
        _ webView: WKWebView,
        createWebViewWith configuration: WKWebViewConfiguration,
        for navigationAction: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if let url = navigationAction.request.url, ["http", "https"].contains(url.scheme?.lowercased()) {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptAlertPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping () -> Void
    ) {
        let alert = NSAlert()
        alert.messageText = "Veilo"
        alert.informativeText = message
        alert.addButton(withTitle: "OK")
        alert.beginSheetModal(for: window) { _ in completionHandler() }
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptConfirmPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping (Bool) -> Void
    ) {
        let alert = NSAlert()
        alert.messageText = "Veilo"
        alert.informativeText = message
        // Cancel comes first and so answers Return: the question may be a delete.
        let cancel = alert.addButton(withTitle: L("Abbrechen", "Cancel", "Annuler", "Annulla"))
        alert.addButton(withTitle: L("Bestätigen", "Confirm", "Confirmer", "Conferma"))
        // A button has one key equivalent and Return took it: Escape needs its own way to Cancel.
        let esc = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
            guard event.keyCode == 53, event.window === alert.window else { return event }
            cancel.performClick(nil)
            return nil
        }
        alert.beginSheetModal(for: window) { resp in
            if let esc = esc { NSEvent.removeMonitor(esc) }
            completionHandler(resp == .alertSecondButtonReturn)
        }
    }

    // MARK: - WKNavigationDelegate (open external links in default browser)

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }
        let scheme = url.scheme?.lowercased() ?? ""
        if scheme == "about" {
            decisionHandler(.allow)
            return
        }
        if let port = backendPort, scheme == "http",
           (url.host == "127.0.0.1" || url.host == "localhost"), url.port == port {
            decisionHandler(.allow)
            return
        }
        if scheme == "http" || scheme == "https" {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.cancel)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if let url = backendURL, backendProcess?.isRunning == true {
            webView.load(URLRequest(url: url))
        } else {
            showErrorScreen(
                title: L("Die Anzeige wurde unerwartet beendet", "The view stopped unexpectedly", "L’affichage s’est arrêté de façon inattendue", "La visualizzazione si è interrotta inaspettatamente"),
                detail: L("Klicken Sie auf «Erneut versuchen», um Veilo neu zu starten.", "Click “Try again” to restart Veilo.", "Cliquez sur «\u{00A0}Réessayer\u{00A0}» pour redémarrer Veilo.", "Clicchi su «Riprova» per riavviare Veilo.")
            )
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        pageLoadFailed(error)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        pageLoadFailed(error)
    }

    private func pageLoadFailed(_ error: Error) {
        // Only network errors: WebKit's own domain also reports loads this app cancelled on purpose (external links).
        let err = error as NSError
        guard err.domain == NSURLErrorDomain, err.code != NSURLErrorCancelled else { return }
        showErrorScreen(
            title: L("Die Seite konnte nicht geladen werden", "The page could not be loaded", "La page n’a pas pu être chargée", "Non è stato possibile caricare la pagina"),
            detail: L("Klicken Sie auf «Erneut versuchen», um Veilo neu zu starten.", "Click “Try again” to restart Veilo.", "Cliquez sur «\u{00A0}Réessayer\u{00A0}» pour redémarrer Veilo.", "Clicchi su «Riprova» per riavviare Veilo."),
            technical: err.localizedDescription
        )
    }
}

final class RetryHandler: NSObject, WKScriptMessageHandler {
    private let action: () -> Void
    init(_ action: @escaping () -> Void) { self.action = action }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        action()
    }
}

final class SaveHandler: NSObject, WKScriptMessageHandler {
    private let action: (String, String) -> Void
    init(_ action: @escaping (String, String) -> Void) { self.action = action }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any],
              let filename = body["filename"] as? String,
              let text = body["text"] as? String else { return }
        action(filename, text)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
