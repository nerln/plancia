// Le Impostazioni (⌘,): la lingua, lo stile (Sistema o Legno), l'aspetto, la dimensione del testo e i
// riepiloghi scritti da un modello. Il tema non e' un pulsante nella finestra.

import SwiftUI

/// Come l'app si veste: segue il sistema, oppure sempre chiaro o sempre scuro.
enum Aspetto: String, CaseIterable, Identifiable {
    case sistema, chiaro, scuro
    var id: String { rawValue }

    @MainActor var titolo: String {
        switch self {
        case .sistema: return tr("Sistema", "System")
        case .chiaro: return tr("Chiaro", "Light")
        case .scuro: return tr("Scuro", "Dark")
        }
    }

    var schema: ColorScheme? {
        switch self {
        case .sistema: return nil
        case .chiaro: return .light
        case .scuro: return .dark
        }
    }
}

struct Impostazioni: View {
    @Environment(Lingua.self) private var lingua
    @AppStorage("aspetto") private var aspetto = Aspetto.sistema.rawValue
    @AppStorage(StileApp.chiave) private var stile = StileApp.sistema.rawValue
    @AppStorage(DimensioneTesto.chiave) private var passoTesto = DimensioneTesto.predefinito

    var body: some View {
        let scelta = Binding<String>(get: { lingua.codice }, set: { lingua.imposta($0) })
        Form {
            Picker(tr("Lingua", "Language"), selection: scelta) {
                Text("Italiano").tag("it")
                Text("English").tag("en")
            }
            Picker(tr("Stile", "Style"), selection: $stile) {
                ForEach(StileApp.allCases) { Text($0.titolo).tag($0.rawValue) }
            }
            Picker(tr("Aspetto", "Appearance"), selection: $aspetto) {
                ForEach(Aspetto.allCases) { Text($0.titolo).tag($0.rawValue) }
            }
            LabeledContent(tr("Dimensione del testo", "Text size")) {
                HStack {
                    Button {
                        passoTesto = DimensioneTesto.limita(passoTesto - 1)
                    } label: { Image(systemName: "textformat.size.smaller") }
                        .disabled(passoTesto <= 0)
                        .help(tr("Riduci", "Smaller"))
                    Text("\(DimensioneTesto.percentuale(passoTesto))%")
                        .monospacedDigit()
                        .frame(minWidth: 44)
                    Button {
                        passoTesto = DimensioneTesto.limita(passoTesto + 1)
                    } label: { Image(systemName: "textformat.size.larger") }
                        .disabled(passoTesto >= DimensioneTesto.passi.count - 1)
                        .help(tr("Ingrandisci", "Larger"))
                    Button(tr("Reale", "Actual")) { passoTesto = DimensioneTesto.predefinito }
                        .disabled(passoTesto == DimensioneTesto.predefinito)
                }
            }
            SezioneRiepiloghi()
        }
        .formStyle(.grouped)
        .frame(width: 440)
        .fixedSize(horizontal: false, vertical: true)
        .preferredColorScheme((Aspetto(rawValue: aspetto) ?? .sistema).schema)
    }
}

/// L'interruttore dei riepiloghi (plancia/riepiloghi.py): spento non parte nessun modello, da
/// nessuna strada. Lo stato e il conto stanno sul server: la finestra li legge quando si apre.
private struct SezioneRiepiloghi: View {
    @State private var acceso = false
    @State private var modello = "haiku"
    @State private var quando = "mano"
    @State private var conto = ""
    @State private var pronto = false
    @State private var errore: String?

    var body: some View {
        Section {
            Toggle(tr("Riepiloghi", "Summaries"), isOn: Binding(get: { acceso }, set: { manda(["acceso": $0]) }))
                .disabled(!pronto)
            if acceso {
                Picker(tr("Chi scrive", "Who writes"), selection: Binding(get: { modello }, set: { manda(["modello": $0]) })) {
                    Text("Haiku").tag("haiku")
                    Text("Sonnet").tag("sonnet")
                    Text("Opus").tag("opus")
                }
                Picker(tr("Quando", "When"), selection: Binding(get: { quando }, set: { manda(["quando": $0]) })) {
                    Text(tr("Solo quando lo chiedo", "Only when I ask")).tag("mano")
                    Text(tr("Una volta al giorno", "Once a day")).tag("giorno")
                    Text(tr("Quando cambia qualcosa", "When something changes")).tag("cambiamento")
                }
                if !conto.isEmpty { Text(conto).font(.callout).foregroundStyle(.secondary) }
            }
            if let errore { Text(errore).font(.callout).foregroundStyle(.red) }
        } footer: {
            Text(tr("Scadenze, decisioni, consumi e che cosa si è mosso vengono dai tuoi dati: non costano niente e restano anche da spento. Acceso, un modello scrive tre frasi: la cosa di oggi, il perché e il riassunto.",
                    "Deadlines, decisions, usage and what moved come from your data: they cost nothing and stay when this is off. When on, a model writes three sentences: the one thing, why, and the summary."))
                .font(.callout)
                .foregroundStyle(.secondary)
        }
        .task { chiedi("GET", nil) }
    }

    private func manda(_ cosa: [String: Any]) { chiedi("POST", cosa) }

    private func chiedi(_ metodo: String, _ corpo: [String: Any]?) {
        API.request("/api/riepiloghi", method: metodo, body: corpo) { j, err in
            errore = err
            guard let j else { return }
            pronto = true
            acceso = j["acceso"] as? Bool ?? false
            modello = j["modello"] as? String ?? "haiku"
            quando = j["quando"] as? String ?? "mano"
            conto = Self.conto(j)
        }
    }

    /// Quanto e' costato davvero, come lo dice il comando `claude`.
    private static func conto(_ j: [String: Any]) -> String {
        guard let u = j["ultimo"] as? [String: Any] else { return tr("Non ne ha ancora scritto nessuno.", "None written yet.") }
        if let esito = u["esito"] as? String, esito != "ok" { return tr("L'ultimo non è riuscito: ", "The last one failed: ") + esito }
        let numero = { (d: [String: Any], k: String) in (d[k] as? NSNumber)?.doubleValue ?? 0 }
        let soldi = { (n: Double) in n.formatted(.number.precision(.fractionLength(n < 0.1 ? 4 : 2)).locale(Locale(identifier: Conf.lang))) + " $" }
        let s = j["settimana"] as? [String: Any] ?? [:]
        return tr("L'ultimo: ", "Last one: ") + soldi(numero(u, "dollari")) + tr(" a listino. In sette giorni: ", " at list price. In seven days: ")
            + soldi(numero(s, "dollari")) + "."
    }
}
