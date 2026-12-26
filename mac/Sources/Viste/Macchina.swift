// Macchina: quello che gira sul Mac, letto da faro (`faro json`). faro resta il motore,
// col suo codice e le sue prove; questa vista lo legge e basta.
//
// Le regole di faro che valgono anche qui (vedi il CLAUDE.md di faro):
// - le sonde partono solo mentre la vista e' visibile (`.task` si ferma da solo quando la
//   vista sparisce), mai in un ciclo dell'app o del server: una lettura per schermata;
// - nessun pid passa da Plancia a faro: "Chiudi gli orfani" lancia `faro reap --execute`,
//   che ricalcola la lista da solo, dopo aver mostrato `faro reap` e chiesto conferma;
// - quello che faro legge (righe di comando, cartelle) e' dato: si mostra, non si esegue.

import AppKit
import SwiftUI

extension Sezione {
    /// Le sezioni da mostrare: Macchina solo se su questo Mac c'e' il comando faro.
    static var visibili: [Sezione] { allCases.filter { $0 != .macchina || Faro.eseguibile() != nil } }
}

/// Una riga di `faro json`.
struct RigaFaro: Identifiable, Hashable {
    let id: String
    let strato: String
    let nome: String
    let stato: String
    let rss: Int
    let eta: Int?
    let quando: String
    let dettaglio: String
    let allarme: Bool
}

struct MemoriaFaro: Hashable {
    let totale: Int
    let usata: Int
    let compressa: Int
    let swapTotale: Int
    let swapUsata: Int
    let pressione: Int      // 1 normale, 2 avviso, 4 critica (come kern.memorystatus)
    let liberaPct: Int
}

@MainActor @Observable
final class Faro {
    var righe: [RigaFaro] = []
    var memoria: MemoriaFaro?
    var letto: Date?
    var manca = false
    var errore: String?

    /// Dove sta il comando faro: un'app aperta dal Finder non ha il PATH della shell.
    nonisolated static func eseguibile() -> URL? {
        let casa = FileManager.default.homeDirectoryForCurrentUser.path
        let candidati = ["\(casa)/.local/bin/faro", "/opt/homebrew/bin/faro", "/usr/local/bin/faro"]
        return candidati.first { FileManager.default.isExecutableFile(atPath: $0) }.map(URL.init(fileURLWithPath:))
    }

    /// Lancia faro con questi argomenti, fuori dal thread principale, come argv (mai una shell).
    nonisolated static func lancia(_ argomenti: [String], attesa: TimeInterval = 90) async -> (codice: Int32, uscita: String)? {
        guard let exe = eseguibile() else { return nil }
        return await Task.detached(priority: .utility) { () -> (Int32, String)? in
            let p = Process()
            p.executableURL = exe
            p.arguments = argomenti
            let tubo = Pipe()
            p.standardOutput = tubo
            p.standardError = tubo
            p.standardInput = FileHandle.nullDevice
            do { try p.run() } catch { return nil }
            let scadenza = DispatchTime.now() + attesa
            DispatchQueue.global().asyncAfter(deadline: scadenza) { if p.isRunning { p.terminate() } }
            let dati = tubo.fileHandleForReading.readDataToEndOfFile()
            p.waitUntilExit()
            return (p.terminationStatus, String(decoding: dati, as: UTF8.self))
        }.value
    }

    /// Una lettura sola di `faro json`.
    func leggi() async {
        guard !Istantanee.attive else { return }
        guard Faro.eseguibile() != nil else { manca = true; return }
        manca = false
        guard let r = await Faro.lancia(["json"], attesa: 60), r.codice == 0,
              let d = (try? JSONSerialization.jsonObject(with: Data(r.uscita.utf8))) as? [String: Any] else {
            errore = tr("faro non ha risposto", "faro did not answer")
            return
        }
        errore = nil
        func intero(_ v: Any?) -> Int? {
            if let n = v as? Int { return n }
            if let n = v as? Double { return Int(n) }
            if let s = v as? String { return Int(s) }
            return nil
        }
        if let m = d["memoria"] as? [String: Any] {
            memoria = MemoriaFaro(totale: intero(m["total"]) ?? 0, usata: intero(m["used"]) ?? 0,
                                  compressa: intero(m["compressed"]) ?? 0,
                                  swapTotale: intero(m["swap_total"]) ?? 0, swapUsata: intero(m["swap_used"]) ?? 0,
                                  pressione: intero(m["pressione"]) ?? 1, liberaPct: intero(m["libero_pct"]) ?? 0)
        }
        righe = ((d["righe"] as? [[String: Any]]) ?? []).enumerated().map { i, r in
            RigaFaro(id: "\(r["id"] as? String ?? "riga")#\(i)",
                     strato: r["strato"] as? String ?? "",
                     nome: r["nome"] as? String ?? "",
                     stato: r["stato"] as? String ?? "",
                     rss: intero(r["rss"]) ?? 0,
                     eta: intero(r["eta"]),
                     quando: r["quando"] as? String ?? "",
                     dettaglio: String((r["dettaglio"] as? String ?? "").prefix(200)),
                     allarme: (r["allarme"] as? Bool) ?? false)
        }
        letto = Date()
    }

    /// Finche' la vista e' visibile: una lettura ogni 15 secondi. Si ferma quando la vista sparisce.
    func ciclo() async {
        while !Task.isCancelled {
            await leggi()
            try? await Task.sleep(for: .seconds(15))
        }
    }

    var orfani: [RigaFaro] { righe.filter { $0.strato == "orfani" } }
}

/// Un'azione di faro da confermare: prima il piano (la prova a secco), poi l'esecuzione.
struct AzioneFaro: Identifiable {
    let id = UUID()
    let titolo: String
    let bottone: String
    let argomenti: [String]
    var piano: String
    var esito: String?
}

struct VistaMacchina: View {
    @State private var faro = Faro()
    @State private var azione: AzioneFaro?
    @State private var lavora = false

    private static let strati: [(chiave: String, it: String, en: String)] = [
        ("orfani", "Orfani", "Orphans"),
        ("sessioni", "Sessioni vive", "Live sessions"),
        ("permanenti", "Sempre accesi", "Always on"),
        ("pianificati", "Pianificati", "Scheduled"),
        ("servizi", "Servizi", "Services"),
    ]

    var body: some View {
        Group {
            if faro.manca {
                ContentUnavailableView(tr("faro non c'è", "faro is missing"),
                                       systemImage: "gauge.with.dots.needle.33percent",
                                       description: Text(tr("Questa vista legge il comando faro (~/.local/bin/faro).",
                                                            "This view reads the faro command (~/.local/bin/faro).")))
            } else {
                List {
                    if let m = faro.memoria { Section { memoria(m) } }
                    if let e = faro.errore { Text(e).foregroundStyle(.secondary) }
                    ForEach(Self.strati, id: \.chiave) { s in
                        let righe = faro.righe.filter { $0.strato == s.chiave }
                        if !righe.isEmpty {
                            Section(tr(s.it, s.en) + "  \(righe.count)") {
                                ForEach(righe) { riga($0) }
                            }
                        }
                    }
                }
                .safeAreaInset(edge: .top) { comandi }
            }
        }
        .task { await faro.ciclo() }
        .sheet(item: $azione) { a in foglio(a) }
    }

    private var comandi: some View {
        HStack(spacing: 10) {
            if let t = faro.letto {
                Text(tr("letto alle ", "read at ") + t.formatted(date: .omitted, time: .shortened))
                    .font(.footnote).foregroundStyle(.secondary)
            }
            Spacer()
            Button(tr("Chiudi gli orfani", "Close orphans")) {
                prepara(AzioneFaro(titolo: tr("Chiudere gli orfani?", "Close the orphans?"),
                                   bottone: tr("Chiudi gli orfani", "Close orphans"),
                                   argomenti: ["reap", "--execute"], piano: ""), prova: ["reap"])
            }
            .disabled(faro.orfani.isEmpty || lavora)
            Button(tr("Notte", "Night")) {
                prepara(AzioneFaro(titolo: tr("Preparare la macchina per la notte?", "Get the machine ready for the night?"),
                                   bottone: tr("Vai", "Go"),
                                   argomenti: ["notte", "--execute"], piano: ""), prova: ["notte"])
            }
            .disabled(lavora)
        }
        .padding(.horizontal, 16).padding(.vertical, 8)
        .background(.bar)
    }

    private func memoria(_ m: MemoriaFaro) -> some View {
        let gb = { (b: Int) in String(format: "%.1f GB", Double(b) / 1_073_741_824) }
        let colore: Color = m.pressione >= 4 ? .red : (m.pressione >= 2 ? .orange : .green)
        return HStack(spacing: 18) {
            Label(m.pressione >= 4 ? tr("Memoria critica", "Memory critical")
                  : (m.pressione >= 2 ? tr("Memoria sotto pressione", "Memory under pressure")
                     : tr("Memoria normale", "Memory normal")),
                  systemImage: "memorychip").foregroundStyle(colore)
            Text(tr("usata ", "used ") + "\(gb(m.usata)) / \(gb(m.totale))")
            Text("swap \(gb(m.swapUsata))")
            Text(tr("libera \(m.liberaPct)%", "free \(m.liberaPct)%"))
            Spacer()
        }
        .font(.callout)
    }

    private func riga(_ r: RigaFaro) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Image(systemName: r.allarme ? "exclamationmark.triangle.fill" : "circle.fill")
                .font(.caption2)
                .foregroundStyle(r.allarme ? Color.orange : Color.secondary.opacity(0.4))
            VStack(alignment: .leading, spacing: 2) {
                Text(r.nome).lineLimit(1)
                if !r.dettaglio.isEmpty {
                    Text(r.dettaglio).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            Spacer()
            if !r.quando.isEmpty { Text(r.quando).font(.caption).foregroundStyle(.secondary) }
            if r.rss > 0 {
                Text(ByteCountFormatter.string(fromByteCount: Int64(r.rss), countStyle: .memory))
                    .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            }
            Text(r.stato).font(.caption).foregroundStyle(.secondary)
        }
    }

    /// Prima la prova a secco di faro (cosa farebbe), poi il foglio con la conferma.
    private func prepara(_ a: AzioneFaro, prova: [String]) {
        lavora = true
        Task {
            let r = await Faro.lancia(prova)
            var a = a
            a.piano = r?.uscita.trimmingCharacters(in: .whitespacesAndNewlines) ?? tr("faro non ha risposto", "faro did not answer")
            azione = a
            lavora = false
        }
    }

    private func foglio(_ a: AzioneFaro) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(a.titolo).font(.headline)
            ScrollView {
                Text(a.esito ?? a.piano)
                    .font(.system(.callout, design: .monospaced))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(minHeight: 160, maxHeight: 360)
            HStack {
                Spacer()
                if a.esito == nil {
                    Button(tr("Annulla", "Cancel"), role: .cancel) { azione = nil }
                        .keyboardShortcut(.cancelAction)
                    Button(a.bottone, role: .destructive) { esegui(a) }
                        .disabled(lavora)
                } else {
                    Button(tr("Fatto", "Done")) { azione = nil }
                        .keyboardShortcut(.defaultAction)
                }
            }
        }
        .padding(20)
        .frame(width: 560)
    }

    private func esegui(_ a: AzioneFaro) {
        lavora = true
        Task {
            let r = await Faro.lancia(a.argomenti, attesa: 120)
            var fatto = a
            fatto.esito = r?.uscita.trimmingCharacters(in: .whitespacesAndNewlines) ?? tr("faro non ha risposto", "faro did not answer")
            azione = fatto
            lavora = false
            await faro.leggi()
        }
    }
}
