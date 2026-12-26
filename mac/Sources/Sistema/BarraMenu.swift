// La voce nella barra dei menu: le stesse azioni della 1.x.

import AppKit

extension DelegatoApp {
    func costruisciMenuBar() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.image = NSImage(systemSymbolName: "location.north.circle",
                                   accessibilityDescription: "Plancia")
            button.image?.isTemplate = true
        }
        let menu = NSMenu()
        if Conf.jarvisAcceso { menu.addItem(voceMenu("Jarvis  ⌥Spazio", #selector(apriJarvis), "j")) }
        menu.addItem(voceMenu("Riepilogo vocale", #selector(riepilogoVocale), "r"))
        menu.addItem(voceMenu("Chiedi a Plancia", #selector(apriVoce), "d"))
        menu.addItem(NSMenuItem.separator())
        menu.addItem(voceMenu("Apri Plancia", #selector(apriFinestra), "o"))
        menu.addItem(voceMenu("Apri nel browser", #selector(apriNelBrowser), "b"))
        menu.addItem(voceMenu("Aggiorna i dati", #selector(sincronizza), "u"))
        menu.addItem(voceMenu("Salva una schermata", #selector(schermata), "s"))
        // La macchina e gli strumenti del porto si leggono da due comandi, faro e capitaneria:
        // su un Mac che non li ha queste voci non ci sono.
        let macchina = Sezione.visibili.contains(.macchina), capitaneria = MenuStrumenti.eseguibile() != nil
        if macchina || capitaneria { menu.addItem(NSMenuItem.separator()) }
        if macchina { menu.addItem(voceMenu("Macchina…", #selector(apriMacchina), "m")) }
        if capitaneria {
            let strumenti = NSMenuItem(title: "Strumenti", action: nil, keyEquivalent: "")
            let sotto = NSMenu(title: "Strumenti")
            sotto.delegate = MenuStrumenti.condiviso
            strumenti.submenu = sotto
            menu.addItem(strumenti)
        }
        // Compare solo finche' serve: una voce di menu che non serve piu' e' rumore.
        if Conf.jarvisAcceso, !AscoltoContinuo.stato.micro || !AscoltoContinuo.stato.voce {
            menu.addItem(NSMenuItem.separator())
            menu.addItem(voceMenu("Attiva la voce…", #selector(chiediPermessi), ""))
        }
        menu.addItem(NSMenuItem.separator())
        menu.addItem(voceMenu("Esci da Plancia", #selector(esci), "q"))
        statusItem.menu = menu
    }

    private func voceMenu(_ titolo: String, _ sel: Selector, _ tasto: String) -> NSMenuItem {
        let item = NSMenuItem(title: titolo, action: sel, keyEquivalent: tasto)
        item.target = self
        return item
    }

    @objc func apriMacchina() {
        apriFinestra()
        Archivio.condiviso.vai(.macchina)
    }

    @objc func apriVoce() { voce.apri() }
    /// L'unica porta verso il pannello: spento, non lo crea nemmeno.
    @objc func apriJarvis() {
        guard Conf.jarvisAcceso else { return Log.write("jarvis è spento: non si apre") }
        jarvis.apri()
    }
    @objc func riepilogoVocale() { voce.apriEriepiloga() }

    /// La dashboard web resta come ripiego: la stessa che serve al browser.
    @objc func apriNelBrowser() {
        if let u = URL(string: Conf.base) { NSWorkspace.shared.open(u) }
    }

    /// Chiede al server di rileggere le fonti e poi rilegge quello che l'app mostra.
    @objc func sincronizza() {
        Task { @MainActor in
            await Archivio.condiviso.sincronizza()
            try? await Task.sleep(nanoseconds: 2_000_000_000)
            await Archivio.condiviso.aggiorna()
        }
    }
}


/// Il sottomenu "Strumenti": quello che mostrava capitaneria (`capitaneria json`), letto
/// quando lo apri e mai altrimenti. Si mostra subito l'ultima lettura e la si rinfresca
/// fuori dal thread principale: il menu non aspetta mai un comando.
final class MenuStrumenti: NSObject, NSMenuDelegate {
    static let condiviso = MenuStrumenti()
    private var righe: [String] = []
    private var letto = false

    func menuNeedsUpdate(_ menu: NSMenu) {
        riempi(menu)
        Task.detached(priority: .utility) {
            let nuove = MenuStrumenti.leggi()
            await MainActor.run {
                self.righe = nuove
                self.letto = true
                self.riempi(menu)
            }
        }
    }

    @MainActor private func riempi(_ menu: NSMenu) {
        menu.removeAllItems()
        let testi = righe.isEmpty ? [letto ? "capitaneria non risponde" : "lettura…"] : righe
        for t in testi { menu.addItem(NSMenuItem(title: t, action: nil, keyEquivalent: "")) }
    }

    nonisolated static func eseguibile() -> String? {
        let casa = FileManager.default.homeDirectoryForCurrentUser.path
        return ["\(casa)/.local/bin/capitaneria", "/opt/homebrew/bin/capitaneria",
                "/usr/local/bin/capitaneria"].first { FileManager.default.isExecutableFile(atPath: $0) }
    }

    /// Una riga per strumento: pallino pieno se gira, cosa fa, file non committati.
    nonisolated static func leggi() -> [String] {
        guard let exe = eseguibile() else { return [] }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: exe)
        p.arguments = ["json"]
        let tubo = Pipe()
        p.standardOutput = tubo
        p.standardError = FileHandle.nullDevice
        p.standardInput = FileHandle.nullDevice
        do { try p.run() } catch { return [] }
        DispatchQueue.global().asyncAfter(deadline: .now() + 15) { if p.isRunning { p.terminate() } }
        let dati = tubo.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        guard let lista = (try? JSONSerialization.jsonObject(with: dati)) as? [[String: Any]] else { return [] }
        return lista.compactMap { s in
            guard let nome = s["nome"] as? String else { return nil }
            let gira = ((s["gira"] as? Int) ?? 0) > 0
            let cosa = String(((s["cosa"] as? String) ?? "").prefix(48))
            let sporchi = (s["sporchi"] as? Int) ?? 0
            return "\(gira ? "●" : "○") \(nome) — \(cosa)" + (sporchi > 0 ? "  · \(sporchi) da committare" : "")
        }
    }
}
