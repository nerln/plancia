"""La pagina (plancia/pagina.py, recapito.py, consumo.py): il formato, le voci dai dati,
le risposte che tornano alla sessione che ha chiesto, e che cosa non deve comparire."""

import json
import os
import re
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

SID = "aaaaaaaa-0000-4000-8000-00000000000%d"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                    "0000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


def esegui(prova) -> None:
    a_parte.lancia(__file__, prova)
    _parole(prova)


def _parole(prova):
    """Le due lingue della pagina hanno le stesse chiavi e gli stessi segnaposto."""
    js = (a_parte.RADICE / "web" / "pagina.js").read_text("utf-8")
    lingue = {}
    for lingua, corpo in re.findall(r"^  (it|en): \{\n(.*?)^  \},", js, re.S | re.M):
        lingue[lingua] = {k: sorted(set(re.findall(r"\{(\w+)\}", v[1:-1]))) for k, v in re.findall(
            r"""(\w+): ('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")""", corpo)}
    prova("pagina.js: italiano e inglese hanno le stesse frasi",
          set(lingue["it"]) == set(lingue["en"]) and len(lingue["it"]) > 90,
          str(set(lingue["it"]) ^ set(lingue["en"])))
    prova("pagina.js: e gli stessi segnaposto",
          all(lingue["it"][k] == lingue["en"][k] for k in lingue["it"]),
          str([k for k in lingue["it"] if lingue["it"][k] != lingue["en"].get(k)]))
    usate = set(re.findall(r"\bP\('(\w+)'[,)]", js))
    prova("pagina.js: nessuna frase usata e mai scritta", usate <= set(lingue["it"]),
          str(usate - set(lingue["it"])))


def dentro(prova) -> None:
    from plancia import (actions, compartimenti_viste as viste, config, consumo, esclusi, ingest,
                         mcp, pagina, recapito, richiamo, store)
    a_parte.configura()
    base = Path(os.environ["PROVA_BASE"])
    conn = store.connect()
    store.init_db(conn)
    oggi = datetime.now().astimezone()
    giorno = lambda n: (oggi + timedelta(days=n)).strftime("%Y-%m-%d")
    fa = lambda ore: (datetime.now(timezone.utc) - timedelta(hours=ore)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def rifiuta(f):
        try:
            f()
        except actions.BadInput as exc:
            return str(exc)
        return ""

    def blocco(tipo, chiave="oggi", **k):
        return next(b for b in pagina.componi(conn, chiave, "it", **k)["blocchi"] if b["tipo"] == tipo)

    # ------------------------------------------------------------ dai dati
    faro = store.upsert_project(conn, "faro", "Faro", auto=0, next_action="accendere", _force=True)
    nascosto = store.upsert_project(conn, "nascosto", "Nascosto", auto=0, hidden=1, _force=True)
    conn.execute("UPDATE projects SET hidden=1 WHERE id=?", (nascosto,))
    prova("senza scadenze la cosa di adesso e' il prossimo passo di un progetto",
          blocco("una_cosa")["voci"][0]["titolo"] == "accendere")
    for titolo, due, prio in (("Vicina", giorno(2), 1), ("Lontana", giorno(40), 1),
                              ("In ritardo", giorno(-5), 2), ("Vecchia", giorno(-60), 1)):
        actions.task_add(conn, titolo, project="faro", due=due, priority=prio)
    s = blocco("scadenze")
    prova("scadenze: le vicine e quelle in ritardo da poco, in ordine; le vecchie si contano",
          [(v["titolo"], v["ritardo"]) for v in s["voci"]] == [("In ritardo", True), ("Vicina", False)]
          and s["vecchie"] == 1, str(s))
    u = blocco("una_cosa")
    prova("la cosa di adesso viene dai dati: la scadenza importante piu' vicina, e dice perche'",
          u["fonte"] == "dati" and u["voci"][0]["titolo"] == "Vicina"
          and "fra 2 giorni" in u["voci"][0]["perche"] and "Faro" in u["voci"][0]["perche"], str(u))
    for r in (("faro-app", faro), ("segreto", nascosto)):
        conn.execute("INSERT INTO repos(name, project_id) VALUES(?,?)", r)
    for i, (repo, msg, ore) in enumerate((("faro-app", "feat: la lampada gira", 1), ("faro-app", "seconda", 2),
                                          ("faro-app", "Merge branch x", .5), ("segreto", "non si vede", 1),
                                          ("faro-app", "di tre giorni fa", 72))):
        conn.execute("INSERT INTO commits(repo, sha, message, date) VALUES(?,?,?,?)",
                     (repo, f"sha{i}", msg, fa(ore)))
    conn.execute("INSERT INTO sessions(session_id, title, ended_at, project_id) VALUES(?,?,?,?)",
                 (SID % 9, "Chat sola", fa(3), None))
    conn.commit()
    m = blocco("mosse")["voci"]
    prova("mosse: i commit di un repo in una riga, senza etichette, merge, nascosti ne' vecchi",
          [v["titolo"] for v in m] == ["la lampada gira", "Chat sola"]
          and m[0]["dettaglio"] == "2 commit", str(m))
    prova("la settimana guarda sette giorni, la pagina del progetto solo il suo",
          blocco("mosse", "settimana")["voci"][0]["commit"] == 3
          and [v["titolo"] for v in blocco("mosse", "progetto:faro")["voci"]] == ["la lampada gira"])

    # ------------------------------------------------------------ consumi
    f = base / "t.jsonl"
    riga = lambda i, ts, out: json.dumps({"type": "assistant", "timestamp": ts, "message": {
        "id": i, "usage": {"input_tokens": 10, "output_tokens": out}, "content": []}},
        separators=(",", ":"))
    ts = fa(0)
    f.write_text("\n".join([riga("msg_a", ts, 7), riga("msg_a", ts, 7), riga("msg_b", ts, 5)]) + "\n", "utf-8")
    acc = ingest.scan_session_file(f, 0)
    prova("consumi: un messaggio ripetuto su piu' righe si conta una volta",
          acc["giorni"] == {consumo.giorno_locale(ts): [12, 20]}, str(acc["giorni"]))
    consumo.salva(conn, SID % 9, acc["giorni"], da_capo=True)
    consumo.salva(conn, SID % 9, {consumo.giorno_locale(ts): [3, 0]})
    c = blocco("consumi")
    prova("consumi: sommati per giorno e per chat, con tutti e sette i giorni",
          c["totale"] == 15 and len(c["giorni"]) == 7 and c["chat"][0]["titolo"] == "Chat sola"
          and "cwd" not in c["chat"][0], str(c))
    conn.execute("UPDATE sessions SET file=?, bytes_scanned=? WHERE session_id=?",
                 (str(f), f.stat().st_size, SID % 9))
    consumo.recupera(conn)
    prova("consumi: il recupero dalle trascrizioni gia' lette da' gli stessi numeri, una volta sola",
          blocco("consumi")["totale"] == 12 and consumo.recupera(conn) == 0)

    # ------------------------------------------------------------ scrivere
    v = pagina.scrivi(conn, "una_cosa", "Fai questo", perche="Perche' si'", autore="regia")
    u = blocco("una_cosa")
    prova("una cosa scritta vince su quella dai dati e dice chi l'ha scritta",
          u["voci"][0]["titolo"] == "Fai questo" and u["voci"][0]["autore"] == "regia" and u["fonte"] == "scritta")
    prova("e vale per oggi: domani non c'e' piu'",
          blocco("una_cosa", adesso=oggi + timedelta(days=1))["fonte"] == "dati" and v["scade_at"])
    prova("una decisione senza 'se_si' si rifiuta", "se_si" in rifiuta(
        lambda: pagina.scrivi(conn, "decisioni", "X", domanda="Va bene?")))
    prova("un campo che il tipo non ha si rifiuta, non si perde in silenzio", "domnda" in rifiuta(
        lambda: pagina.scrivi(conn, "decisioni", "X", domnda="?")))
    prova("un testo troppo lungo si rifiuta e dice il tetto", "140" in rifiuta(
        lambda: pagina.scrivi(conn, "idee", "x" * 141)))
    prova("un collegamento javascript: si rifiuta", rifiuta(
        lambda: pagina.scrivi(conn, "da_provare", "X", url="javascript:alert(1)")))
    (base / "foto.png").write_bytes(PNG)
    (base / "chiave.txt").write_text("segreto", "utf-8")
    prova("un'immagine che non e' un'immagine si rifiuta", rifiuta(
        lambda: pagina.scrivi(conn, "da_provare", "X", immagine=str(base / "chiave.txt"))))
    x = pagina.scrivi(conn, "da_provare", "Con foto", immagine=str(base / "foto.png"))
    (base / "foto.png").unlink()
    prova("l'immagine e' una copia: sparito l'originale resta",
          (pagina.cartella_immagini() / x["dati"]["immagine"]).read_bytes() == PNG)

    chiedi = lambda n=1, **k: pagina.scrivi(conn, "decisioni", k.pop("titolo", "Pubblico?"), **dict(
        dict(domanda="Pubblico?", se_si="va online", sessione=SID % n, agente="claude"), **k))
    d1 = chiedi()
    prova("la stessa chiave riscrive, non raddoppia", chiedi(perche="nuovo")["id"] == d1["id"]
          and len(blocco("decisioni")["voci"]) == 1)
    p = pagina.scrivi(conn, "idee", "Per il faro", project_id=faro)
    prova("una voce con un progetto si vede anche sulla pagina del progetto",
          [i["id"] for i in blocco("idee", "progetto:faro")["voci"]] == [p["id"]]
          and not blocco("decisioni", "progetto:faro")["voci"])

    # ------------------------------------------------------------ le risposte
    prova("chat chiusa: la carta dice che la trova quando si riapre",
          blocco("decisioni")["voci"][0]["destino"]["come"] == "riapre")
    (config.CLAUDE_DIR / "sessions" / f"{os.getpid()}.json").write_text(
        json.dumps({"sessionId": SID % 1}), "utf-8")
    prova("chat aperta senza ormeggio: la legge al prossimo messaggio",
          recapito.destino(conn, pagina.voce(conn, d1["id"]))["come"] == "prossimo")
    r = pagina.rispondi(conn, d1["id"], "si", "ma stasera")
    prova("la risposta aspetta: nei primi secondi non parte",
          r["recapito"] == "in partenza" and recapito.parti(conn) == [] and not recapito.ritira(SID % 1))
    pagina.annulla(conn, d1["id"])
    prova("annullata in tempo non lascia traccia", recapito.parti(conn, recapito.fra(60)) == []
          and pagina.voce(conn, d1["id"])["stato"] == "aperta")
    prova("«cambia» senza dire che cosa si rifiuta", rifiuta(lambda: pagina.rispondi(conn, d1["id"], "cambia")))
    pagina.rispondi(conn, d1["id"], "si", "ma stasera")
    prova("due risposte alla stessa domanda no", rifiuta(lambda: pagina.rispondi(conn, d1["id"], "no")))
    esiti = []

    def in_un_filo():
        c2 = store.connect()
        esiti.append(recapito.parti(c2, recapito.fra(60)))
        c2.close()
    fili = [threading.Thread(target=in_un_filo) for _ in range(4)]
    [t.start() for t in fili]
    [t.join() for t in fili]
    prova("quattro processi insieme ne mandano una sola", sorted(map(len, esiti)) == [0, 0, 0, 1], str(esiti))

    hook = lambda nome, evento, testo="": subprocess.run(
        [sys.executable, str(a_parte.RADICE / "bin" / nome)], capture_output=True, encoding="utf-8",
        input=json.dumps({"hook_event_name": evento, "session_id": SID % 1, "cwd": str(base), "prompt": testo}))
    h = hook("plancia-richiamo", "UserPromptSubmit", "ok")
    testo = json.loads(h.stdout or "{}").get("hookSpecificOutput", {}).get("additionalContext", "")
    prova("l'hook la consegna al primo messaggio, anche corto: domanda, si', nota e conferma in chat",
          all(x in testo for x in ("Pubblico?", ": sì.", "va online", "ma stasera", "chiedi conferma qui")), h.stdout + h.stderr)
    prova("e una volta sola", hook("plancia-richiamo", "UserPromptSubmit", "ok").stdout == "")
    pagina.annulla(conn, d1["id"])
    testo = json.loads(hook("plancia-hook", "SessionStart").stdout or "{}").get(
        "hookSpecificOutput", {}).get("additionalContext", "")
    prova("annullata dopo la partenza manda il ritiro, e la chat riaperta lo legge",
          "annullata" in testo and "aspetta" in testo, testo)
    lunga = "R" * 900
    prova("le risposte non si tagliano mai: a farne le spese sono le memorie",
          lunga in richiamo.uscita_hook([{"nome": "m", "descrizione": "d" * 900, "tipo": "x",
                                          "progetto": "", "scope": "", "corpo": "c" * 900}] * 3, prima=lunga))

    # con ormeggio: la casella di posta, all'id della sessione
    arrivi = base / "posta.jsonl"
    sys.path.insert(0, str(a_parte.QUI))
    import _finti
    (config.CLAUDE_DIR / "ormeggio" / "bin").mkdir(parents=True)
    finta = lambda codice: _finti.crea_finto(
        config.CLAUDE_DIR / "ormeggio" / "bin", "posta",
        "import json, sys\nopen(%r, 'a', encoding='utf-8').write(json.dumps([sys.argv[1:], "
        "sys.stdin.read()]) + '\\n')\nsys.exit(%d)\n" % (str(arrivi), codice))
    finta(0)
    if recapito.posta_bin():
        prova("con ormeggio e la chat aperta la risposta arriva subito",
              recapito.destino(conn, pagina.voce(conn, d1["id"]))["come"] == "subito")
        r = pagina.rispondi(conn, d1["id"], "no", subito=True)
        a, messaggio = json.loads(arrivi.read_text("utf-8").splitlines()[-1])
        prova("va all'id della sessione, senza passare dagli hook",
              r["recapito"] == "consegnata" and a == ["scrivi", SID % 1, recapito.MITTENTE]
              and ": no." in messaggio and not recapito.ritira(SID % 1), str(a))
        d2 = chiedi(2, titolo="Alla casella", rispondi_a="regia")
        prova("rispondi_a manda alla casella indicata, e la carta lo dice prima",
              recapito.destino(conn, d2) == {"come": "casella", "chat": "regia", "sessione": ""}
              and pagina.rispondi(conn, d2["id"], "si", subito=True)["recapito"] == "consegnata"
              and json.loads(arrivi.read_text("utf-8").splitlines()[-1])[0][1] == "regia")
        finta(1)
        d3 = chiedi(3, titolo="Posta rotta")
        prova("se la posta non va, la prende l'hook: la risposta non si perde",
              pagina.rispondi(conn, d3["id"], "si", subito=True)["recapito"] == "in attesa"
              and "Posta rotta" in recapito.ritira(SID % 3))
    else:
        for n in range(4):
            prova(f"ormeggio {n}", True, "saltato: la posta di ormeggio e' un comando di shell")
    import shutil
    shutil.rmtree(config.CLAUDE_DIR / "ormeggio")
    d4 = chiedi(4, titolo="Di Codex", agente="codex")
    prova("Codex la legge da Plancia, e nessun hook la riceve al suo posto",
          recapito.destino(conn, d4)["come"] == "codex"
          and pagina.rispondi(conn, d4["id"], "si", subito=True)["recapito"] == "in attesa"
          and not recapito.ritira(SID % 4)
          and pagina.risposte(conn, SID % 4)[0]["risposta"] == "si")
    d5 = chiedi(5, titolo="Di nessuno", sessione="")
    prova("senza una chat che ha chiesto resta la frase da copiare",
          pagina.rispondi(conn, d5["id"], "si", subito=True)["recapito"] == "da copiare")
    prova("riscrivere la stessa domanda non riapre una risposta data, una domanda diversa si'",
          chiedi(5, titolo="Di nessuno", sessione="")["stato"] == "si"
          and chiedi(5, titolo="Di nessuno", sessione="", se_si="altro")["stato"] == "aperta")

    # ------------------------------------------------------------ esportare e importare
    dati = pagina.esporta(conn, "oggi")
    grezzo = json.dumps(dati, ensure_ascii=False)
    prova("si esporta senza sessioni, cartelle ne' immagini",
          SID % 1 not in grezzo and str(base) not in grezzo and '"immagine"' not in grezzo)
    prima = [(x["tipo"], x["chiave"], x["stato"]) for x in dati["voci"]]
    conn.execute("DELETE FROM voci")
    pagina.importa(conn, json.loads(grezzo))
    dopo = [(x["tipo"], x["chiave"], x["stato"]) for x in pagina.esporta(conn, "oggi")["voci"]]
    prova("e si rimette uguale, senza far partire le risposte gia' date",
          sorted(prima) == sorted(dopo) and len(dopo) > 4 and recapito.parti(conn, recapito.fra(60)) == [],
          str(set(prima) ^ set(dopo)))
    prova("un file qualunque si rifiuta", "schema" in rifiuta(lambda: pagina.importa(conn, {"voci": []})))
    pagina.imposta(conn, "oggi", ["mosse", {"tipo": "scadenze", "giorni": 60}])
    prova("i blocchi si scelgono e si ordinano, e si torna al modello",
          [b["tipo"] for b in pagina.componi(conn)["blocchi"]] == ["mosse", "scadenze"]
          and "Lontana" in [v["titolo"] for v in blocco("scadenze")["voci"]]
          and [b["tipo"] for b in pagina.imposta(conn, "oggi")["blocchi"]]
          == [b["tipo"] for b in pagina.MODELLI["giornata"]])
    prova("un blocco inventato si rifiuta", rifiuta(lambda: pagina.imposta(conn, "oggi", ["boh"])))

    # ------------------------------------------------------------ quello che non deve comparire
    chiedi(6, titolo="Sorpresa Zefiro", domanda="Monto Zefiro?")
    pagina.scrivi(conn, "idee", "Idea normale", cwd="/lavori/zefiro/film")
    conn.execute("INSERT INTO commits(repo, sha, message, date) VALUES('faro-app','shaz','ZEFIRO finito',?)", (fa(1),))
    conn.execute("INSERT INTO sessions(session_id, title, ended_at, radici_toccate) VALUES(?,?,?,?)",
                 (SID % 7, "Montaggio", fa(1), json.dumps({"/lavori/zefiro": 3})))
    actions.task_add(conn, "Mostrare Zefiro", due=giorno(1), priority=1)
    prova("senza parole escluse Zefiro si vede", "efiro" in json.dumps(pagina.componi(conn)))
    n = pagina.aperte(conn)
    a_parte.configura(parole_escluse=["zefiro"])
    tutto = json.dumps([pagina.componi(conn), pagina.componi(conn, "settimana"), pagina.esporta(conn)])
    prova("una parola esclusa non compare: voci, commit, task, chat e cartelle",
          "efiro" not in tutto.lower().replace("zefiro", "efiro") and "Montaggio" not in tutto
          and "Idea normale" not in tutto and pagina.aperte(conn) == n - 1, tutto[:300])
    a_parte.configura(parole_escluse=[])
    (base / "privato").mkdir()
    pagina.scrivi(conn, "idee", "Da una cartella privata", cwd=str(base / "privato"))
    escl = {"cartelle": [os.path.realpath(base / "privato")], "sessioni": {SID % 6}}
    esclusi.purga(conn, dict(esclusi.carica(conn=conn), **escl))
    resta = [r["titolo"] for r in conn.execute("SELECT titolo FROM voci")]
    prova("la pulizia delle cartelle e delle sessioni private toglie anche le loro voci",
          "Sorpresa Zefiro" not in resta and "Da una cartella privata" not in resta and "Idea normale" in resta, str(resta))

    # ------------------------------------------------------------ MCP e comando
    prova("il tool `plancia` ha l'azione pagina, e nessun tool in piu'",
          "pagina" in mcp.CODA and len(mcp.TOOLS) == 7 and "decisioni" in mcp.CODA["pagina"]["description"])
    os.environ["CLAUDE_CODE_SESSION_ID"] = SID % 1
    e = json.loads(mcp.call_tool("plancia", {"azione": "pagina", "op": "scrivi", "tipo": "decisioni",
                                             "titolo": "Da un agente", "domanda": "Vado?", "se_si": "vado",
                                             "progetto": "faro"}))
    r = pagina.voce(conn, e["id"])
    prova("un agente scrive: la voce sa da che sessione viene e dove tornera' la risposta",
          r["sessione"] == SID % 1 and r["progetto"] == "faro" and e["destino"]["sessione"] == SID % 1, str(e))
    pagina.rispondi(conn, e["id"], "si", subito=True)
    prova("op=risposte da' all'agente le risposte alle sue domande",
          [x["titolo"] for x in json.loads(mcp.call_tool("plancia", {"azione": "pagina", "op": "risposte"}))]
          == ["Da un agente"])
    prova("un progetto che non c'e' si dice", "inesistente" in rifiuta(lambda: mcp.call_tool(
        "plancia", {"azione": "pagina", "op": "scrivi", "tipo": "idee", "titolo": "x", "progetto": "boh"})))
    del os.environ["CLAUDE_CODE_SESSION_ID"]
    (config.CLAUDE_DIR / "sessions" / f"{os.getpid()}.json").unlink()    # adesso scrive una persona
    cli = lambda *a: subprocess.run([sys.executable, str(a_parte.RADICE / "bin" / "plancia"), "pagina", *a],
                                    capture_output=True, encoding="utf-8")
    x = cli("scrivi", "--tipo", "decisioni", "titolo=Dal terminale", "domanda=Ci sei?", "se-si=rispondo")
    numero = re.search(r"n\. (\d+)", x.stdout)
    prova("dal terminale si scrive, si legge e si risponde",
          bool(numero) and "Ci sei?" in cli("leggi").stdout
          and "no, da copiare" in cli("rispondi", numero.group(1), "no").stdout, x.stdout + x.stderr)
    cli("nascondi", "Terminale")
    prova("nascondi aggiunge una parola senza ripeterla sullo schermo",
          "Dal terminale" not in cli("leggi").stdout and config.load_config()["parole_escluse"] == ["Terminale"]
          and "Terminale" not in cli("nascondi").stdout)
    a_parte.configura(parole_escluse=[])

    # ------------------------------------------------------------ HTTP
    from http.server import ThreadingHTTPServer
    from plancia import api
    srv = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def http(metodo, percorso, corpo=None, token=True):
        r = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{percorso}", method=metodo,
                                   data=json.dumps(corpo).encode() if corpo is not None else None)
        if token:
            r.add_header("X-Plancia-Token", config.get_token())
        try:
            with urllib.request.urlopen(r, timeout=20) as x:
                grezzo = x.read()
                return x.status, json.loads(grezzo) if "json" in x.headers["Content-Type"] else grezzo
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
    recapito.FINESTRA = 0
    foto = pagina.scrivi(conn, "da_provare", "Foto", immagine=_scrivi(base / "f.png", PNG))
    prova("la pagina risponde, e una scrittura senza token no",
          http("GET", "/api/pagina?p=oggi")[1]["schema"] == pagina.SCHEMA
          and http("POST", "/api/pagina/voce", {"tipo": "idee", "titolo": "x"}, token=False)[0] == 403)
    prova("l'immagine di una voce si apre, un altro file del computer no",
          http("GET", f"/api/pagina/immagine/{foto['id']}.png") == (200, PNG)
          and http("GET", "/api/pagina/immagine/999999.png")[0] == 404
          and http("GET", "/api/pagina/immagine/..%2f..%2fconfig.json")[0] == 404)
    d6 = chiedi(8, titolo="Dal browser")
    c, corpo = http("POST", f"/api/pagina/voce/{d6['id']}/risposta", {
        "risposta": "si", "impronta": pagina.impronta(d6)})
    for _ in range(100):
        if pagina.voce(conn, d6["id"])["recapito"] == "in attesa":
            break
        time.sleep(0.1)
    prova("un tocco dal browser parte da solo e arriva alla sessione",
          c == 200 and corpo["stato"] == "si" and "Dal browser" in recapito.ritira(SID % 8), str(corpo)[:200])
    prova("chi scrive dal browser non puo' spacciarsi per una sessione",
          http("POST", "/api/pagina/voce", {"tipo": "idee", "titolo": "Mia", "sessione": SID % 1})[0] == 200
          and conn.execute("SELECT sessione, autore FROM voci WHERE titolo='Mia'").fetchone()[:] == ("", "tu"))

    # ------------------------------------------------------------ l'ultima pagina, subito
    prova("un nome lungo coi due punti si accorcia, uno corto no",
          pagina.corto("Tesi: il titolo di lavoro di marzo") == "Tesi" and pagina.corto("Faro: uno") == "Faro: uno")
    fresca = http("GET", "/api/pagina?p=oggi&lang=it")[1]
    prova("la pagina porta con se' i prossimi passi e i suggerimenti: una richiesta sola",
          all(k in next(b for b in fresca["blocchi"] if b["tipo"] == t) for t, k in
              (("prossimi", "dati"), ("proposte", "voci"))))
    prova("l'ultima pagina composta si riapre subito, e solo quella",
          http("GET", "/api/pagina?p=oggi&lang=it&subito=1")[1] == fresca
          and http("GET", "/api/pagina?p=settimana&lang=it&subito=1")[1] is None)
    a_parte.configura(parole_escluse=["qualcosa"])
    prova("cambiato quello che si puo' vedere, non si mostra piu' nemmeno per un istante",
          http("GET", "/api/pagina?p=oggi&lang=it&subito=1")[1] is None)
    a_parte.configura(parole_escluse=[])

    # ------------------------------------------------------------ compartimenti
    if os.name == "nt":
        for n in range(3):
            prova(f"compartimenti {n}", True, "saltato: non supportato su Windows")
        return
    (base / "alfa").mkdir()
    a_parte.configura(compartimenti={"alfa": {"cartelle": [str(base / "alfa")]}, "predefinito": {}})
    pagina.scrivi(conn, "idee", "Di alfa", cwd=str(base / "alfa"))
    vede = lambda chi: {v["titolo"] for v in next(b for b in http(
        "GET", "/api/pagina?p=oggi&compartimento=" + chi)[1]["blocchi"] if b["tipo"] == "idee")["voci"]}
    prova("una voce di un compartimento si vede solo da li'",
          vede("alfa") == {"Di alfa"} and "Di alfa" not in vede("predefinito") and "Mia" in vede("predefinito"),
          str((vede("alfa"), vede("predefinito"))))
    da_alfa = conn.execute("SELECT id FROM voci WHERE titolo='Di alfa'").fetchone()[0]
    prova("e dal predefinito non si tocca", http("PATCH", f"/api/pagina/voce/{da_alfa}", {"stato": "tolta"})[0] == 400
          and pagina.voce(conn, da_alfa)["stato"] == "aperta")
    v = viste.apri_vista("alfa", dashboard=True)
    prova("quello che nasce guardando da un compartimento ne porta il nome",
          viste.tag_di(v.lettura) == "alfa" and viste.tag_di(conn) == "")
    v.chiudi()
    srv.shutdown()


def _scrivi(f, dati):
    f.write_bytes(dati)
    return str(f)


if __name__ == "__main__":
    a_parte.dentro_al_processo(dentro)
