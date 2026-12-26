"""Jarvis, il pannello vocale dell'app Mac, e' spento di serie (26/12/2026).

Il codice resta, dietro `"jarvis": true` in config.json. Qui si prova che senza quella chiave:

1. il server non risponde alle rotte del pannello e non scalda ne' il modello ne' la voce, mentre
   la scheda della dashboard (`conferma`, `rifiuta`: il pulsante Rilancia) funziona come prima;
2. `plancia jarvis` lo dice, esce 1 e non fa niente, e non compare nell'elenco dei comandi;
3. l'app Mac non registra la scorciatoia, non mostra voci di menu, non apre il pannello e non
   chiede il microfono, nemmeno in «Chiedi a Plancia» (letto nei sorgenti: aprirla qui no);
4. README, sito, testo della skill e guida della dashboard non ne parlano;
5. la prova che apre il pannello sullo schermo non fa parte del rilascio e da sola non parte.
"""

import contextlib
import io
import json
import re
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent.parent


class _Gestore:
    def __init__(self):
        self.dati, self.codice = None, None

    def _json(self, dati, code=200):
        self.dati, self.codice = dati, code


def esegui(prova):
    from plancia import agente, cli, config, jarvis, setup_claude, voice

    file, prima = config.CONFIG_FILE, None
    if file.exists():
        prima = file.read_text("utf-8")
    vere = (jarvis.sessione_lettura, voice.scalda_neurale, jarvis.esegui)
    partiti = []

    def imposta(**chiavi):
        file.parent.mkdir(parents=True, exist_ok=True)
        d = json.loads(prima) if prima else {}
        d.pop("jarvis", None)
        d.update(chiavi)
        file.write_text(json.dumps(d), "utf-8")

    def chiedi(percorso, corpo=None):
        g = _Gestore()
        gestita = jarvis.rotta(g, "POST", percorso, dict({"lang": "it"}, **(corpo or {})), lambda: None)
        return gestita, g

    try:
        # ---- 1. il server
        prova("jarvis e' spento di serie", config.DEFAULTS.get("jarvis") is False)
        imposta()
        spento = not jarvis.acceso()
        for v in ("true", 1, None, False):
            imposta(jarvis=v)
            spento = spento and not jarvis.acceso()
        prova("...e lo accende solo un true esplicito", spento)
        imposta(jarvis=True)
        prova("...che lo accende davvero", jarvis.acceso())
        imposta()
        jarvis.sessione_lettura = lambda lang: partiti.append("modello")
        voice.scalda_neurale = lambda lang=None: partiti.append("voce")
        for percorso in jarvis.ROTTE_PANNELLO:
            gestita, g = chiedi(percorso, {"testo": "apri task"})
            prova(f"spento: {percorso} risponde 409 e lo dice",
                  gestita and g.codice == 409 and g.dati.get("spento") is True
                  and "spento" in g.dati.get("errore", ""), str((g.codice, g.dati)))
        prova("spento: scaldare non avvia niente", agente.scalda("it") is False and not partiti, str(partiti))
        gestita, g = chiedi("/api/jarvis/rifiuta", {"id": "non-esiste"})
        prova("spento: la scheda della dashboard si butta come prima", gestita and g.codice == 200, str(g.dati))
        gestita, g = chiedi("/api/jarvis/conferma", {"id": "non-esiste"})
        prova("spento: ...e si conferma come prima", gestita and g.codice == 200, str(g.dati))

        # ---- 2. il comando
        jarvis.esegui = lambda *a, **k: partiti.append("esegui")
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            codice = cli.main(["jarvis", "ricordami", "di", "comprare", "il", "toner"])
        prova("spento: `plancia jarvis` esce 1, dice come si accende e non fa niente",
              codice == 1 and '"jarvis": true' in err.getvalue() and not partiti,
              str((codice, err.getvalue(), partiti)))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
            cli.main(["--help"])
        prova("...e non compare nell'aiuto", len(out.getvalue()) > 200 and "arvis" not in out.getvalue(),
              "\n".join(r for r in out.getvalue().splitlines() if "arvis" in r))
    finally:
        jarvis.sessione_lettura, voice.scalda_neurale, jarvis.esegui = vere
        if prima is None:
            with contextlib.suppress(OSError):
                file.unlink()
        else:
            file.write_text(prima, "utf-8")

    # ---- 3. l'app Mac
    def swift(nome):
        return (RADICE / "mac" / "Sources" / nome).read_text("utf-8")
    conf, delegato, barra, azioni, comandi = map(swift, (
        "Sistema/Conf.swift", "Sistema/Delegato.swift", "Sistema/BarraMenu.swift",
        "Sistema/Azioni.swift", "Guscio/Comandi.swift"))
    prova("app: l'interruttore e' la stessa chiave del server, spento se manca",
          'settings["jarvis"] as? Bool ?? false' in conf)
    prova("app: la scorciatoia globale si registra solo da acceso",
          re.search(r"if Conf\.jarvisAcceso \{\s+Scorciatoia\.azione = [^\n]+\s+Scorciatoia\.registra\(\)\s+\}", delegato)
          and delegato.count("Scorciatoia.registra()") == 1)
    prova("app: il pannello ha una porta sola, chiusa da spento",
          re.search(r"func apriJarvis\(\) \{\s+guard Conf\.jarvisAcceso else", barra))
    prova("app: nella barra dei menu le voci di Jarvis e del microfono ci sono solo da acceso",
          "if Conf.jarvisAcceso { menu.addItem(voceMenu(\"Jarvis" in barra
          and "if Conf.jarvisAcceso, !AscoltoContinuo" in barra)
    prova("app: ...e nel menu Voce anche",
          re.search(r"if Conf\.jarvisAcceso \{\s+Button\(\"Jarvis\"\)", comandi)
          and re.search(r"if Conf\.jarvisAcceso \{\s+Divider\(\)\s+Button\(tr\(\"Attiva la voce", comandi))
    guardia = azioni.find('if !Conf.jarvisAcceso, azione == "jarvis" || azione == "permessi"')
    prova("app: plancia://jarvis e plancia://permessi da spento non fanno niente",
          0 < guardia < azioni.find("switch azione {"))

    # «Chiedi a Plancia» resta, ma si scrive e si legge
    chiedi = swift("Sistema/Voce.swift")
    prova("app: «Chiedi a Plancia» da spento non ha il pulsante del microfono e non lo apre",
          "private let aVoce = Conf.jarvisAcceso" in chiedi
          and "if aVoce { bottoni.insert((bottoneParla" in chiedi
          and re.search(r"@objc func parla\(\) \{\s+guard aVoce else \{ return \}", chiedi)
          and chiedi.count("listener.start(") == 1)
    prova("...non risponde a voce", '"voce": aVoce' in chiedi and "guard self.aVoce else { return }" in chiedi)
    prova("...e chiusa la finestra ferma ascolto e voce",
          "panel.delegate = self" in chiedi
          and "func windowWillClose(_ notification: Notification) { ferma() }" in chiedi)

    # ---- 4. i testi
    testi = {n: (RADICE / n).read_text("utf-8") for n in
             ("README.md", "README.it.md", "site/index.html", "skills/plancia/SKILL.md")}
    testi.update({"skill it": setup_claude.skill_text("it"), "skill en": setup_claude.skill_text("en")})
    for nome, testo in testi.items():
        prova(f"testi: {nome} non parla di Jarvis", len(testo) > 500 and "jarvis" not in testo.lower())
    # la guida della dashboard lo raccontava senza nominarlo: si cercano i tasti e il microfono
    web = "".join((RADICE / "web" / f).read_text("utf-8") for f in ("app.js", "pagina.js", "index.html"))
    resti = [x for x in ("⌥Spa", "pannello vocale", "voice panel", "plancia://permessi", "plancia://jarvis")
             if x in web or any(x in t for t in testi.values())]
    prova("testi: nessuno manda ancora ai tasti, al pannello o al microfono", len(web) > 100000 and not resti, str(resti))

    # ---- 5. la prova che apre finestre
    rilascio = (RADICE / "tools" / "rilascia.sh").read_text("utf-8")
    finestre = (RADICE / "tools" / "prova-jarvis-mac.sh").read_text("utf-8")
    prova("il rilascio non lancia la prova che apre il pannello",
          "bash tools/prova-mac.sh" in rilascio and "bash tools/prova-jarvis-mac.sh" not in rilascio)
    guardia = finestre.find('if [ "${PLANCIA_PROVA_FINESTRE:-}" != "1" ]; then')
    prova("...che da sola si ferma prima di fare qualunque cosa",
          0 < guardia < finestre.find("mktemp") and guardia < finestre.find("swiftc")
          and "exit 0" in finestre[guardia:guardia + 220])
