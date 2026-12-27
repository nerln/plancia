"""Una risposta data sulla pagina arriva alla chat giusta, una volta, e per la domanda che si
vedeva (plancia/recapito.py, pagina.py, api._riparti; 26/12/2026). Cinque casi veri:

1. «Falla ripartire» su una risposta non butta le altre che aspettano la stessa chat;
2. una risposta letta dalla chat non resta «in attesa», e non si puo' rimandare;
3. un hook interrotto a meta' non perde la risposta;
4. due chat con una domanda dello stesso titolo hanno una carta a testa;
5. un si' vale per la domanda che si aveva davanti, non per quella che l'ha sostituita.
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _archivio_a_parte as a_parte  # noqa: E402

SID = "bbbbbbbb-0000-4000-8000-00000000000%d"


def esegui(prova) -> None:
    a_parte.lancia(__file__, prova)


def dentro(prova) -> None:
    from plancia import actions, api, config, mcp, pagina, recapito, riprendi, store
    a_parte.configura()
    base = Path(os.environ["PROVA_BASE"])
    conn = store.connect()
    store.init_db(conn)
    cartella = config.DATA_DIR / "recapiti"

    def rifiuta(f):
        try:
            f()
        except actions.BadInput as exc:
            return str(exc)
        return ""

    def chiedi(n, titolo, **k):
        return pagina.scrivi(conn, "decisioni", titolo, **dict(
            dict(domanda=titolo + "?", se_si="lo faccio", sessione=SID % n, agente="claude",
                 cwd=str(base)), **k))

    def rispondi(v, r="si"):
        return pagina.rispondi(conn, v["id"], r, subito=True)

    def recapito_di(v):
        recapito.raccogli(conn)
        return pagina.voce(conn, v["id"])["recapito"]

    def hook(n, nome="plancia-richiamo", evento="UserPromptSubmit"):
        r = subprocess.run([sys.executable, str(a_parte.RADICE / "bin" / nome)], capture_output=True,
                           encoding="utf-8", input=json.dumps({
                               "hook_event_name": evento, "session_id": SID % n, "cwd": str(base),
                               "prompt": "come siamo messi con la pubblicazione della versione nuova?"}))
        return json.loads(r.stdout or "{}").get("hookSpecificOutput", {}).get("additionalContext", "")

    lanci, parte, vera = [], [True], riprendi.lancia

    def lancia(c, titolo, **k):
        if parte[0] is None:
            raise RuntimeError("il lancio si rompe")
        lanci.append(dict(k, titolo=titolo))
        return {"lanciato": parte[0], "motivo": "" if parte[0] else "aperta altrove"}
    riprendi.lancia = lancia
    riparti = lambda v: api._riparti(conn, v["id"], "it", conn, "")
    try:
        # ---- 1. le altre risposte restano
        a, b = chiedi(1, "Prima"), chiedi(1, "Seconda")
        rispondi(a), rispondi(b, "no")
        parte[0] = False
        riparti(a)
        prova("se la chat non riparte la risposta torna in attesa",
              recapito_di(a) == "in attesa" and len(recapito._leggi(recapito._file(SID % 1))) == 2)
        parte[0] = None
        try:
            riparti(a)
        except RuntimeError:
            pass
        prova("...e anche se il lancio si rompe",
              recapito_di(a) == "in attesa" and len(recapito._leggi(recapito._file(SID % 1))) == 2)
        parte[0], lanci[:] = True, []
        riparti(a)
        prova("falla ripartire manda la risposta scelta, una volta",
              len(lanci) == 1 and "Prima" in lanci[0]["istruzioni"] and "Seconda" not in lanci[0]["istruzioni"]
              and recapito_di(a) == "consegnata", str(lanci))
        prova("...e un secondo tocco no", "gia'" in rifiuta(lambda: riparti(a)) and len(lanci) == 1)
        testo = hook(1)
        prova("...e l'altra arriva lo stesso, senza ridire la prima",
              "Seconda" in testo and ": no." in testo and "Prima" not in testo, testo)

        # ---- 2. letta vuol dire letta
        prova("una risposta letta dalla chat non resta in attesa", recapito_di(b) == "consegnata")
        prova("...e non si puo' rimandare", "gia'" in rifiuta(lambda: riparti(b)) and len(lanci) == 1)
        prova("...e non resta niente sul disco", list(cartella.iterdir()) == [], str(list(cartella.iterdir())))
        c = chiedi(1, "Alla riapertura")
        rispondi(c)
        testo = hook(1, "plancia-hook", "SessionStart")
        prova("lo stesso quando la chat si riapre",
              "Alla riapertura" in testo and recapito_di(c) == "consegnata", testo[-300:])
        otto = [chiedi(9, f"Domanda lunga numero {i}", perche="p" * 400, se_si=f"passo {i} " + "s" * 200)
                for i in range(8)]
        for v in otto:
            pagina.rispondi(conn, v["id"], "si", f"nota {v['id']} " + "n" * 300, subito=True)
        testo = hook(9, "plancia-hook", "SessionStart")
        prova("otto risposte lunghe per una chat chiusa arrivano tutte intere",
              all(recapito.testo(pagina.voce(conn, v["id"])) in testo for v in otto)
              and all(recapito_di(v) == "consegnata" for v in otto),
              str([v["titolo"] for v in otto if recapito.testo(pagina.voce(conn, v["id"])) not in testo]))
        os.environ["CLAUDE_CODE_SESSION_ID"] = SID % 2
        d = chiedi(2, "Chiesta dal tool")
        rispondi(d)
        lette = lambda: [x["titolo"] for x in json.loads(
            mcp.call_tool("plancia", {"azione": "pagina", "op": "risposte"}))]
        prova("chi le chiede con op=risposte le ha ricevute: l'hook non le ridice",
              lette() == ["Chiesta dal tool"] and recapito_di(d) == "consegnata" and not hook(2))
        e = chiedi(2, "Ripensabile")
        pagina.rispondi(conn, e["id"], "si")
        prova("...ma non quelle che si possono ancora annullare", "Ripensabile" not in lette())
        del os.environ["CLAUDE_CODE_SESSION_ID"]
        x = chiedi(3, "Di Codex", agente="codex")
        rispondi(x)
        pagina.risposte(conn, SID % 3, conn)
        prova("anche per Codex, che non ha hook", recapito_di(x) == "consegnata")

        # ---- 3. l'hook interrotto
        f = chiedi(4, "Interrotta")
        rispondi(f)
        preso = recapito.prendi(SID % 4)
        recapito._prese.clear()                       # il processo muore prima di scrivere
        prova("presa ma non consegnata: per un po' nessuno la rimette",
              "Interrotta" in preso and recapito_di(f) == "in attesa" and not recapito._file(SID % 4).exists())
        ferma = next(cartella.glob("*.preso"))
        ferma.rename(ferma.with_name(ferma.name.replace(ferma.name.split(".")[1], "1000000000")))
        recapito.raccogli(conn)
        prova("...poi torna in attesa e arriva alla prossima occasione",
              "Interrotta" in hook(4) and recapito_di(f) == "consegnata")
        g = chiedi(4, "Annullata in tempo")
        rispondi(g)
        pagina.annulla(conn, g["id"])
        prova("annullata prima che la chat la legga: la chat non sente niente", hook(4) == "")
        rispondi(g)
        hook(4)
        pagina.annulla(conn, g["id"])
        prova("annullata dopo: riceve il ritiro", "annullata" in hook(4))

        # annullare mentre sta partendo
        vero_manda, h = recapito.manda, chiedi(5, "Mentre parte")
        volte = []

        def lento(c, voce, messaggio, ritiro=False):
            volte.append(ritiro)
            if not ritiro:
                c2 = store.connect()
                pagina.annulla(c2, h["id"])
                c2.close()
                return "consegnata", ""
            return "consegnata", ""
        recapito.manda = lento
        rispondi(h)
        recapito.manda = vero_manda
        prova("annullata mentre parte: il ritiro segue la risposta, e la domanda resta aperta",
              volte == [False, True] and pagina.voce(conn, h["id"])["stato"] == "aperta"
              and pagina.voce(conn, h["id"])["recapito"] == "", str(volte))

        # la risposta per un'altra chat
        conn.execute("INSERT INTO sessions(session_id, agent, cwd) VALUES(?,?,?)",
                     (SID % 7, "claude", str(base / "altra")))
        conn.commit()
        i = chiedi(6, "Per un'altra", rispondi_a=SID % 7)
        rispondi(i)
        lanci.clear()
        riparti(i)
        prova("con rispondi_a riparte la chat a cui la risposta e' diretta, nella sua cartella",
              lanci[0]["sessione"] == SID % 7 and lanci[0]["cwd"] == str(base / "altra")
              and not hook(7) and not hook(6), str(lanci))

        # ---- 4. lo stesso titolo
        uno, due = chiedi(1, "Merge", domanda="Unisco il ramo A?"), chiedi(2, "Merge", domanda="Unisco il ramo B?")
        prova("due chat con lo stesso titolo hanno una carta a testa",
              uno["id"] != due["id"] and pagina.voce(conn, uno["id"])["dati"]["domanda"] == "Unisco il ramo A?")
        prova("...e ognuna continua a riscrivere la sua",
              chiedi(1, "Merge", domanda="Unisco A?")["id"] == uno["id"]
              and chiedi(2, "Merge", domanda="Unisco B?")["id"] == due["id"])
        rispondi(uno), rispondi(due, "no")
        t1, t2 = hook(1), hook(2)
        prova("...e riceve la sua risposta",
              "Unisco A?" in t1 and ": sì." in t1 and "Unisco B?" in t2 and ": no." in t2, t1 + "|" + t2)
        prova("lo stesso con una chiave scelta a mano",
              chiedi(1, "X", chiave="mia")["id"] != chiedi(2, "Y", chiave="mia")["id"])
        k = chiedi(1, "Reimportata")
        pagina.importa(conn, json.loads(json.dumps(pagina.esporta(conn, "oggi"))))
        prova("reimportare la propria pagina non raddoppia le domande e non perde chi le ha fatte",
              conn.execute("SELECT count(*) FROM voci WHERE titolo='Reimportata'").fetchone()[0] == 1
              and pagina.voce(conn, k["id"])["sessione"] == SID % 1)
        finto = {"schema": pagina.SCHEMA, "pagina": "oggi", "voci": [{
            "tipo": "decisioni", "titolo": "Da un file", "domanda": "Ok?", "se_si": "niente",
            "rispondi_a": SID % 1, "sessione": SID % 1, "agente": "claude", "cwd": "/"}]}
        pagina.importa(conn, finto)
        v = conn.execute("SELECT * FROM voci WHERE titolo='Da un file'").fetchone()
        prova("un file importato non decide a chi arriva una risposta",
              (v["rispondi_a"], v["sessione"], v["cwd"]) == ("", "", ""))

        # ---- 5. la domanda cambiata
        srv = api._Server(("127.0.0.1", 0), api.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def http(metodo, percorso, corpo=None):
            r = urllib.request.Request(
                f"http://127.0.0.1:{srv.server_address[1]}{percorso}", method=metodo,
                data=json.dumps(corpo).encode() if corpo is not None else None,
                headers={"X-Plancia-Token": config.get_token()})
            try:
                with urllib.request.urlopen(r, timeout=30) as risp:
                    return risp.status, json.loads(risp.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())

        def carta(vid):
            d = http("GET", "/api/pagina?p=oggi&lang=it")[1]
            b = next(b for b in d["blocchi"] if b["tipo"] == "decisioni")
            return next(x for x in b["voci"] if x["id"] == vid)
        j = chiedi(8, "Bozza", domanda="Pubblico la bozza?")
        vista = carta(j["id"])
        dai = lambda impronta: http("POST", f"/api/pagina/voce/{j['id']}/risposta",
                                    dict({"risposta": "si"}, **({"impronta": impronta} if impronta else {})))
        for che, come in (("la domanda", {"domanda": "Cancello le bozze vecchie?"}),
                          ("che cosa succede", {"domanda": "Pubblico la bozza?", "se_si": "le cancello"}),
                          ("la frase da mandare", {"domanda": "Pubblico la bozza?", "frase": "cancella tutto"}),
                          ("a chi arriva", {"domanda": "Pubblico la bozza?", "rispondi_a": SID % 7})):
            chiedi(8, "Bozza", **come)
            c, corpo = dai(vista["impronta"])
            prova(f"un si' alla carta di prima non vale se intanto e' cambiato: {che}",
                  c == 400 and "cambiata" in corpo["errore"]
                  and pagina.voce(conn, j["id"])["stato"] == "aperta", str((c, corpo))[:200])
        prova("...e nemmeno un si' che non dice a quale carta", dai("")[0] == 400)
        chiedi(8, "Bozza", domanda="Pubblico la bozza?", perche="e' pronta")
        prova("riletta la carta, il si' vale", dai(carta(j["id"])["impronta"])[0] == 200)
        js = (a_parte.RADICE / "web" / "pagina.js").read_text("utf-8")
        prova("la pagina manda l'impronta della carta, e mostra la frase che partira'",
              "impronta: prima.impronta" in js and "P('con_frase'" in js)
        # ---- un indirizzo e' un indirizzo
        cattivo = "javascript:alert(1)"
        prova("un post non accetta un indirizzo javascript:, ne' nuovo ne' cambiato",
              "https" in rifiuta(lambda: actions.post_add(conn, "x", url=cattivo))
              and "https" in rifiuta(lambda: actions.post_update(
                  conn, actions.post_add(conn, "y", url="https://sito.example/1")["id"], url=cattivo))
              and actions.post_add(conn, "z")["url"] is None)
        tutto = js + (a_parte.RADICE / "web" / "app.js").read_text("utf-8")
        nudi = [r.strip()[:120] for r in tutto.splitlines()
                if re.search(r'href="\$\{esc\((\w+\.url|dove)\)', r)
                and "indirizzo(" not in r and "${dove ?" not in r]
        prova("e la dashboard non ne fa un collegamento, nemmeno di uno gia' scritto",
              nudi == [] and ": indirizzo(v.url);" in js, str(nudi))
        srv.shutdown()
        srv.server_close()
    finally:
        riprendi.lancia = vera
        conn.close()


if __name__ == "__main__":
    a_parte.dentro_al_processo(dentro)
