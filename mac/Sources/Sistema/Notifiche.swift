// Notifiche: l'app chiede il permesso all'avvio e pubblica le notifiche di Plancia col
// suo nome e la sua icona. Il riepilogo della mattina (launchd, `plancia recap --daily
// --notify`) arriva da plancia/cli.py:cmd_notifica, che lascia titolo e testo in
// `<dati>/notifiche/<id>.json` e apre plancia://notifica?id=<id> (vedi Azioni.swift).
// Prima passava da osascript e arrivava intestato a Script Editor.

import AppKit
import UserNotifications

enum Notifiche {
    static let categoria = "plancia.riepilogo"
    static let azioneApri = "plancia.apri"
    private static let ascoltatore = Ascoltatore()

    @MainActor private static var preparato = false

    /// Chi ascolta i clic e il pulsante "Apri Plancia". Una volta sola, e anche prima di
    /// una pubblicazione: se l'app parte per un plancia://notifica, l'indirizzo arriva
    /// prima della fine dell'avvio.
    @MainActor private static func prepara() {
        guard !preparato else { return }
        preparato = true
        let centro = UNUserNotificationCenter.current()
        centro.delegate = ascoltatore
        let apri = UNNotificationAction(identifier: azioneApri,
                                        title: tr("Apri Plancia", "Open Plancia"),
                                        options: [.foreground])
        centro.setNotificationCategories([
            UNNotificationCategory(identifier: categoria, actions: [apri], intentIdentifiers: [])
        ])
    }

    @MainActor static func richiedi() {
        prepara()
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
    }

    @MainActor static func pubblica(titolo: String, testo: String) {
        prepara()
        let c = UNMutableNotificationContent()
        c.title = titolo
        c.body = testo
        c.categoryIdentifier = categoria
        let richiesta = UNNotificationRequest(identifier: UUID().uuidString, content: c, trigger: nil)
        UNUserNotificationCenter.current().add(richiesta) { errore in
            if let errore = errore { Log.write("notifica non pubblicata: \(errore.localizedDescription)") }
        }
    }

    /// Legge e toglie il file lasciato da `plancia ... --notify`. L'id e' solo esadecimale:
    /// niente percorsi costruiti da quello che arriva in un indirizzo.
    @MainActor static func daFile(id: String) {
        guard !id.isEmpty, id.count <= 64,
              id.unicodeScalars.allSatisfy({ CharacterSet(charactersIn: "0123456789abcdef").contains($0) })
        else { return }
        let file = Conf.dataDir.appendingPathComponent("notifiche").appendingPathComponent("\(id).json")
        guard let dati = try? Data(contentsOf: file) else { return }
        try? FileManager.default.removeItem(at: file)
        guard let d = (try? JSONSerialization.jsonObject(with: dati)) as? [String: Any],
              let testo = d["testo"] as? String, !testo.isEmpty else { return }
        pubblica(titolo: (d["titolo"] as? String) ?? "Plancia", testo: testo)
    }

    private final class Ascoltatore: NSObject, UNUserNotificationCenterDelegate {
        // anche con l'app in primo piano la notifica si vede
        func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification,
                                    withCompletionHandler fatto: @escaping (UNNotificationPresentationOptions) -> Void) {
            fatto([.banner, .list, .sound])
        }

        // un clic sulla notifica o su "Apri Plancia" apre la finestra
        func userNotificationCenter(_ c: UNUserNotificationCenter, didReceive r: UNNotificationResponse,
                                    withCompletionHandler fatto: @escaping () -> Void) {
            if r.actionIdentifier == UNNotificationDefaultActionIdentifier
                || r.actionIdentifier == Notifiche.azioneApri {
                DispatchQueue.main.async {
                    NSApp.unhide(nil)
                    DelegatoApp.corrente?.apriFinestra()
                }
            }
            fatto()
        }
    }
}
