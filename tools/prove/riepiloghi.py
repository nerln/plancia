"""L'interruttore dei riepiloghi (plancia/riepiloghi.py): spento non parte nessuna chiamata
a un modello da nessuna strada, acceso parte solo quando deve. Si contano le chiamate a un
`claude` finto, che segna ogni volta che lo lanciano."""

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _archivio_a_parte as a_parte  # noqa: E402


def esegui(prova) -> None:
    a_parte.lancia(__file__, prova)


def dentro(prova) -> None:
    from plancia import (actions, api, config, ingest, jarvis, mcp, pagina, recap, riepiloghi,
                         store)
    a_parte.configura()
    conn = store.connect()
    store.init_db(conn)
    actions.task_add(conn, "Chiudere il capitolo", due="2030-01-01", priority=1)
    actions.task_add(conn, "Comprare Zefiro", priority=1)
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def http(metodo, percorso, corpo=None):
        r = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{percorso}", method=metodo,
                                   data=json.dumps(corpo).encode() if corpo is not None else None,
                                   headers={"X-Plancia-Token": config.get_token()})
        try:
            with urllib.request.urlopen(r, timeout=30) as x:
                return x.status, json.loads(x.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def cli(*a):
        return subprocess.run([sys.executable, str(a_parte.RADICE / "bin" / "plancia"), *a],
                              capture_output=True, encoding="utf-8")

    def giro_freddo():
        """Il sync freddo, e il filo del riepilogo che lancia."""
        ingest.sync(modo="freddo", skip_git=True)
        for t in threading.enumerate():
            if t is not threading.current_thread() and t.daemon and "lambda" in t.name:
                t.join(20)

    def tutte_le_strade():
        """Ogni strada che puo' chiedere un riepilogo."""
        actions.task_add(conn, f"Cambia qualcosa {time.time()}")
        http("GET", "/api/pagina?p=oggi&lang=it")
        http("GET", "/api/pagina?p=settimana&lang=it")
        http("GET", "/api/recap?lang=it")
        http("GET", "/api/recap?solo_cache=1&lang=it")
        http("POST", "/api/recap", {"lang": "it", "voce": False})
        http("POST", "/api/recap", {"lang": "it", "voce": False, "mano": True, "engine": "claude"})
        http("POST", "/api/riepiloghi/scrivi", {"lang": "it"})
        http("POST", "/api/jarvis", {"testo": "leggimi il riepilogo", "lang": "it", "voce": False})
        jarvis.esegui("riepilogo", "it")
        mcp.call_tool("plancia", {"azione": "recap"})
        mcp.call_tool("plancia", {"azione": "pagina", "op": "scrivi", "tipo": "idee", "titolo": "Dall'agente"})
        mcp.call_tool("plancia", {"azione": "pagina", "op": "leggi"})
        cli("recap", "--daily")
        cli("recap", "--engine", "claude")
        cli("riepiloghi", "scrivi")
        giro_freddo()

    n = lambda: len(a_parte.chiamate())
    una = lambda: pagina.componi(conn, "oggi", "it")
    blocco = lambda tipo: next(b for b in una()["blocchi"] if b["tipo"] == tipo)

    # ------------------------------------------------------------ spento
    prova("nascono spenti", riepiloghi.impostazioni()["acceso"] is False)
    for rotto in ("si", 1, {"acceso": "true"}, [], {"acceso": 1}):
        a_parte.configura(riepiloghi=rotto)
        if riepiloghi.impostazioni()["acceso"]:
            break
    prova("un'impostazione scritta male vale spento, mai acceso", not riepiloghi.impostazioni()["acceso"], str(rotto))
    a_parte.configura(riepiloghi={"acceso": False, "quando": "cambiamento"})
    tutte_le_strade()
    prova("SPENTO: nessuna chiamata a un modello da nessuna strada", n() == 0, str([c["argv"] for c in a_parte.chiamate()])[:400])
    prova("spento la pagina c'e' tutta, dai dati",
          blocco("una_cosa")["fonte"] == "dati" and blocco("scadenze") and una()["riepiloghi"]["ultimo"] is None)
    d = http("POST", "/api/recap", {"lang": "it", "voce": False})[1]
    prova("e il riepilogo si legge lo stesso, ricavato dai dati",
          d["fonte"] == "modello" and "task" in d["testo"], str(d)[:200])
    prova("«Scrivilo adesso» a interruttore spento si rifiuta", http("POST", "/api/riepiloghi/scrivi", {})[0] == 400)

    # ------------------------------------------------------------ acceso, a mano
    a_parte.configura(parole_escluse=["zefiro"])
    c, s = http("POST", "/api/riepiloghi", {"acceso": True, "quando": "mano", "modello": "sonnet"})
    prova("si accende dalle impostazioni", c == 200 and s["acceso"] and s["modello"] == "sonnet"
          and config.load_config()["riepiloghi"]["acceso"] is True)
    prova("un modello o un quando inventati si rifiutano",
          http("POST", "/api/riepiloghi", {"modello": "gpt"})[0] == 400
          and http("POST", "/api/riepiloghi", {"quando": "sempre"})[0] == 400)
    http("GET", "/api/pagina?p=oggi")
    http("POST", "/api/recap", {"lang": "it", "voce": False})
    cli("recap", "--daily")
    mcp.call_tool("plancia", {"azione": "recap"})
    giro_freddo()
    prova("ACCESO, a mano: da solo non parte niente", n() == 0, str(n()))
    s = http("POST", "/api/riepiloghi/scrivi", {"lang": "it"})[1]
    b, t = blocco("una_cosa"), blocco("testo")
    prova("il pulsante fa una chiamata sola, e scrive le tre frasi",
          n() == 1 and b["fonte"] == "modello" and b["voci"][0]["titolo"] == "Chiudere la prova"
          and b["voci"][0]["perche"] == "Scade domani." and t["voci"][-1]["testo"] == "Una giornata piena.", str(b))
    prova("il conto e' quello che dice il comando: token e costo, dell'ultima e della settimana",
          s["ultimo"]["token_in"] == 123 and s["ultimo"]["token_out"] == 45
          and s["ultimo"]["dollari"] == 0.0123 and s["settimana"]["volte"] == 1, str(s))
    a = a_parte.chiamate()[-1]
    prova("la chiamata e' la piu' leggera: niente impostazioni, MCP, strumenti ne' trascrizione",
          a["argv"][a["argv"].index("--model") + 1] == "sonnet"
          and all(a["argv"][a["argv"].index(k) + 1] == "" for k in ("--setting-sources", "--tools"))
          and {"--strict-mcp-config", "--no-session-persistence"} <= set(a["argv"]), str(a["argv"]))
    prova("una parola esclusa non arriva nemmeno al modello",
          "Chiudere il capitolo" in a["stdin"] and "efiro" not in a["stdin"].lower())
    prova("il riepilogo a voce legge quello scritto, senza riscriverlo",
          http("POST", "/api/recap", {"lang": "it", "voce": False})[1]["testo"] == "Una giornata piena." and n() == 1)
    pagina.scrivi(conn, "una_cosa", "Scritta a mano", autore="tu")
    prova("chi scrive a mano vince sul modello", blocco("una_cosa")["voci"][0]["titolo"] == "Scritta a mano")

    # ------------------------------------------------------------ una volta al giorno
    http("POST", "/api/riepiloghi", {"quando": "giorno"})
    actions.task_add(conn, "Un altro")
    giro_freddo()
    http("POST", "/api/recap", {"lang": "it", "voce": False})
    prova("una volta al giorno: oggi c'e' gia', niente chiamata nuova", n() == 1, str(n()))
    ieri = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    invecchia = lambda ts, nota="x": (conn.execute(
        "UPDATE voci SET aggiornata_at=?, nota=? WHERE agente='riepilogo'", (ts, nota)), conn.commit())
    invecchia(ieri)
    giro_freddo()
    giro_freddo()
    cli("recap", "--daily")
    prova("il giorno dopo una, e una sola", n() == 2, str(n()))

    # ------------------------------------------------------------ a ogni cambiamento
    http("POST", "/api/riepiloghi", {"quando": "cambiamento"})
    actions.task_add(conn, "Cambio")
    giro_freddo()
    prova("a ogni cambiamento, ma non prima di mezz'ora", n() == 2, str(n()))
    oggi = datetime.now().strftime("%Y-%m-%d")
    un_ora_fa = (datetime.now(timezone.utc) - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
    stesso_giorno = datetime.now().hour >= 1    # fra mezzanotte e l'una 45 minuti fa e' ieri
    invecchia(un_ora_fa, "vecchia|it|" + oggi)
    giro_freddo()
    prova("passata mezz'ora il cambiamento conta", n() == 3, str(n()))
    r = conn.execute("SELECT nota FROM voci WHERE agente='riepilogo' AND tipo='testo'").fetchone()
    invecchia(un_ora_fa, r["nota"])
    for i in range(3):
        mcp.call_tool("plancia", {"azione": "pagina", "op": "scrivi", "tipo": "idee", "titolo": f"Idea {i}"})
    giro_freddo()
    prova("un agente che scrive nella pagina non e' un cambiamento", n() == 3 or not stesso_giorno, str(n()))

    # ------------------------------------------------------------ quando va storto, e di nuovo spento
    os.environ["PROVA_CLAUDE_ROTTO"] = "1"
    conn.execute("DELETE FROM voci")
    conn.commit()
    s = http("POST", "/api/riepiloghi/scrivi", {"lang": "it"})[1]
    prova("Claude scollegato: il perche' si vede, la pagina resta quella dai dati",
          "authenticate" in s["ultimo"]["esito"] and blocco("una_cosa")["fonte"] == "dati"
          and http("POST", "/api/recap", {"lang": "it", "voce": False})[1]["fonte"] == "modello", str(s))
    prova("una chiamata non riuscita non si conta nella settimana", s["settimana"]["volte"] == 3, str(s))
    del os.environ["PROVA_CLAUDE_ROTTO"]
    http("POST", "/api/riepiloghi/scrivi", {"lang": "it"})
    prima = n()
    http("POST", "/api/riepiloghi", {"acceso": False})
    tutte_le_strade()
    prova("rispento: niente chiamate, e le frasi del modello non restano in giro",
          n() == prima and blocco("una_cosa")["fonte"] == "dati" and not blocco("testo")["voci"]
          and http("GET", "/api/recap?solo_cache=1&lang=it")[1]["testo"] != "Una giornata piena.",
          str((n(), prima)))
    out = cli("riepiloghi").stdout
    prova("il comando dice lo stato e il conto", "spenti" in out and "$ a listino" in out, out)
    srv.shutdown()


if __name__ == "__main__":
    a_parte.dentro_al_processo(dentro)
