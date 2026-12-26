"""I riepiloghi scritti da un modello: l'interruttore, la chiamata, il conto.

Quasi tutta la pagina del giorno viene dai dati e non costa niente. Tre frasi invece le
puo' scrivere un modello: la cosa di oggi, il suo perche' e il riassunto. Costano crediti,
quindi nascono spente e si accendono con `riepiloghi.acceso` in config.json (Impostazioni,
«Riepiloghi»; `plancia riepiloghi acceso`).

Da qui passa OGNI chiamata che scrive un riepilogo: la pagina, `plancia recap`, il
riepilogo a voce, quello della mattina, il giro freddo del sync. A interruttore spento
nessuna parte, da nessuna strada, e al posto del testo c'e' quello ricavato dai dati
(`recap.render_template`). Lo dimostra tools/prove/riepiloghi.py contando le chiamate.

A interruttore acceso `quando` dice chi puo' farla partire:

    mano         solo una persona che lo chiede (il pulsante, `plancia recap`, la voce)
    giorno       anche da solo, una volta al giorno
    cambiamento  anche da solo, quando cambiano sessioni, commit o task, e non piu' di una
                 volta ogni mezz'ora. Una voce scritta nella pagina da un agente non e' un
                 cambiamento: scrivere nella pagina non fa mai partire un riepilogo

Ogni chiamata lascia una riga in `spese` con i token e il costo che torna il comando
`claude` stesso: il conto mostrato e' misurato, non stimato. Il costo e' quello a listino
dell'API: con un abbonamento non si paga, ma dice quanto ha pesato.
"""

import json
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone

from . import config, piattaforma, store

#: `voci.agente` delle frasi scritte dal modello: le distingue da quelle di chi lavora
AGENTE = "riepilogo"

MODELLI = ("haiku", "sonnet", "opus")
QUANDO = ("mano", "giorno", "cambiamento")
PAUSA_MINUTI = 30

_uno_alla_volta = threading.Lock()

PROMPT = """Ecco i dati veri della giornata di lavoro di chi legge, in JSON. Scrivi in {lingua}.

Rispondi con un solo oggetto JSON, senza altro testo:
{{"cosa": "la cosa sola che conta di piu' adesso, un'azione, al massimo 14 parole",
"perche": "perche' proprio questa, una o due frasi concrete, al massimo 35 parole",
"riassunto": "come sta andando la giornata, detto come a voce, al massimo {parole} parole"}}

Solo quello che c'e' nei dati. Nomi dei progetti e cose cambiate, niente complimenti,
niente slogan, niente elenchi, niente markdown, niente trattini lunghi, niente percorsi di
file. Se non e' successo quasi niente, dillo in una riga.

Dati:
{dati}"""


# --------------------------------------------------------------------------
# l'interruttore
# --------------------------------------------------------------------------

def impostazioni(cfg=None) -> dict:
    """Le impostazioni, con i valori di serie al posto di quelli scritti male: una chiave
    che non si capisce vale spento, mai acceso."""
    grezze = (cfg or config.load_config()).get("riepiloghi")
    grezze = grezze if isinstance(grezze, dict) else {}
    return {"acceso": grezze.get("acceso") is True,
            "modello": grezze.get("modello") if grezze.get("modello") in MODELLI else "haiku",
            "quando": grezze.get("quando") if grezze.get("quando") in QUANDO else "mano"}


def imposta(**nuove) -> dict:
    from .actions import BadInput
    cfg = config.load_config()
    ora = impostazioni(cfg)
    for chiave, ammessi in (("modello", MODELLI), ("quando", QUANDO)):
        v = nuove.get(chiave)
        if v is not None and v not in ammessi:
            raise BadInput(f"{chiave}: {', '.join(ammessi)}")
        ora[chiave] = v or ora[chiave]
    if nuove.get("acceso") is not None:
        ora["acceso"] = nuove["acceso"] is True
    cfg["riepiloghi"] = ora
    config.save_config(cfg)
    return ora


# --------------------------------------------------------------------------
# la chiamata e il conto
# --------------------------------------------------------------------------

def _argomenti(exe, modello) -> list:
    """Il `claude` piu' leggero che c'e': niente impostazioni (quindi niente hook e niente
    CLAUDE.md), niente MCP, niente strumenti, nessuna trascrizione salvata. Il prompt va
    dallo stdin."""
    return [exe, "-p", "--model", modello, "--output-format", "json", "--setting-sources", "",
            "--strict-mcp-config", "--disable-slash-commands", "--tools", "",
            "--no-session-persistence", "--system-prompt",
            "Scrivi il riepilogo del lavoro di chi usa Plancia. Rispondi solo con JSON."]


def chiama(prompt: str, causa: str, timeout=120) -> str:
    """Una chiamata al modello, segnata in `spese`. "" se l'interruttore e' spento, se il
    comando manca o se qualcosa va storto (il perche' resta in `spese.esito`)."""
    from . import recap
    imp = impostazioni()
    if not imp["acceso"]:
        return ""
    exe = recap.claude_bin()
    testo, esito, d, t0 = "", "manca il comando claude", {}, time.time()
    if exe:
        try:
            r = subprocess.run(_argomenti(exe, imp["modello"]), input=prompt,
                               capture_output=True, text=True, timeout=timeout,
                               cwd=str(config.DATA_DIR),
                               env=dict(os.environ, CLAUDE_CODE_DISABLE_TERMINAL_TITLE="1"),
                               **piattaforma.opzioni_figlio(), **piattaforma.opzioni_utf8())
            uscita = (r.stdout or "").strip()
            try:
                d = json.loads(uscita)
                d = d if isinstance(d, dict) else {}
            except ValueError:
                d = {"result": uscita}
            testo = str(d.get("result") or "").strip()
            esito = "ok"
            if r.returncode != 0 or d.get("is_error") or not testo:
                esito = (testo or (r.stderr or "").strip() or "nessuna risposta")[:200]
                testo = ""
        except subprocess.TimeoutExpired:
            esito = f"nessuna risposta in {timeout} secondi"
        except OSError as exc:
            esito = f"il comando claude non parte ({type(exc).__name__})"
    uso = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    conn = store.connect()
    try:
        conn.execute(
            "INSERT INTO spese(quando, causa, modello, token_in, token_out, dollari, "
            "millisecondi, esito) VALUES(?,?,?,?,?,?,?,?)",
            (store.now(), causa, imp["modello"],
             sum(uso.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                           "cache_read_input_tokens")),
             uso.get("output_tokens") or 0, d.get("total_cost_usd"),
             int((time.time() - t0) * 1000), esito))
        conn.commit()
    finally:
        conn.close()
    return testo


def stato(conn) -> dict:
    """L'interruttore e il conto: l'ultima chiamata e gli ultimi sette giorni."""
    ultima = conn.execute(
        "SELECT quando, causa, modello, token_in, token_out, dollari, millisecondi, esito "
        "FROM spese ORDER BY id DESC LIMIT 1").fetchone()
    da = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    s = conn.execute(
        "SELECT COUNT(*) AS volte, COALESCE(SUM(token_in),0) AS token_in, "
        "COALESCE(SUM(token_out),0) AS token_out, COALESCE(SUM(dollari),0) AS dollari "
        "FROM spese WHERE quando>=? AND esito='ok'", (da,)).fetchone()
    return dict(impostazioni(), ultimo=dict(ultima) if ultima else None, settimana=dict(s))


# --------------------------------------------------------------------------
# il riepilogo
# --------------------------------------------------------------------------

def _senza_vietate(x, vietate):
    """`x` senza gli elementi che contengono una parola esclusa: non devono arrivare
    nemmeno al modello."""
    from .pagina import _vietata
    if isinstance(x, list):
        return [_senza_vietate(e, vietate) for e in x if not _vietata(vietate, e)]
    if isinstance(x, dict):
        return {k: _senza_vietate(v, vietate) for k, v in x.items()
                if not isinstance(v, str) or not _vietata(vietate, v)}
    return x


def _leggi(testo: str) -> dict:
    """L'oggetto JSON della risposta, anche dentro un recinto o con qualcosa attorno. Se
    non c'e', tutto il testo e' il riassunto."""
    a, b = testo.find("{"), testo.rfind("}")
    if 0 <= a < b:
        try:
            d = json.loads(testo[a:b + 1])
            if isinstance(d, dict) and d.get("riassunto"):
                return {k: " ".join(str(d.get(k) or "").split())
                        for k in ("cosa", "perche", "riassunto")}
        except ValueError:
            pass
    return {"cosa": "", "perche": "", "riassunto": testo}


def _scritto(conn, tag):
    """L'ultimo riassunto del modello per questo compartimento, o None. Si legge da `main`
    perche' le viste nascondono il resto, non questo: e' gia' cercato per compartimento."""
    return conn.execute(
        "SELECT testo, nota, aggiornata_at FROM main.voci WHERE pagina='oggi' AND tipo='testo' "
        "AND chiave='riepilogo' AND agente=? AND compartimento=?", (AGENTE, tag)).fetchone()


def _tocca(scritto, firma, quando, mano) -> bool:
    """Si puo' chiamare il modello adesso? A mano sempre; da solo, solo se `quando` lo dice."""
    if mano:
        return True
    if quando == "mano":
        return False
    if scritto is None:
        return True
    try:
        fatto = datetime.strptime(scritto["aggiornata_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return True
    if fatto.astimezone().date() != datetime.now().date():
        return True
    return (quando == "cambiamento" and scritto["nota"] != firma
            and datetime.now(timezone.utc) - fatto >= timedelta(minutes=PAUSA_MINUTI))


def racconta(conn, dati: dict, firma: str, lang: str, parole=90, mano=False) -> str:
    """Il riassunto di oggi scritto dal modello, chiamandolo se tocca. "" a interruttore
    spento o se non c'e' niente di scritto: chi chiama usa il testo ricavato dai dati.

    `conn` puo' essere una connessione con le viste dei compartimenti, che non si scrive:
    le frasi si salvano con un'altra, sotto il compartimento di chi guarda."""
    from . import compartimenti_viste as viste, pagina, recap
    imp = impostazioni()
    if not imp["acceso"]:
        return ""
    tag = viste.tag_di(conn)
    if tag is None:
        return ""    # una sessione con segnali di piu' compartimenti non scrive niente
    firma = f"{firma}|{lang}"
    prima = _scritto(conn, tag)
    oggi = prima is not None and str(prima["nota"] or "").endswith(
        f"|{lang}|{datetime.now().strftime('%Y-%m-%d')}")
    firma += "|" + datetime.now().strftime("%Y-%m-%d")
    if not _tocca(prima if oggi else None, firma, imp["quando"], mano):
        return prima["testo"] if oggi else ""
    if not _uno_alla_volta.acquire(blocking=mano):
        return prima["testo"] if oggi else ""
    try:
        conn.commit()    # il modello ci mette secondi: niente blocco di scrittura intanto
        vietate = pagina.parole_escluse()
        compatti = _senza_vietate(recap._compact(dati), vietate)
        compatti["decisioni_che_aspettano"] = [
            v["titolo"] for v in pagina._scritte(conn, "oggi", pagina._adesso(), None, vietate)
            .get("decisioni", []) if v["stato"] == "aperta"][:8]
        risposta = chiama(PROMPT.format(lingua=recap.NOMI_LINGUA[lang], parole=parole,
                                        dati=json.dumps(compatti, ensure_ascii=False, indent=1)),
                          "a mano" if mano else imp["quando"])
        if not risposta:
            return prima["testo"] if oggi else ""
        d = _leggi(risposta)
        scrive = store.connect()
        try:
            chi = {"pagina": "oggi", "agente": AGENTE, "autore": imp["modello"].capitalize(),
                   "compartimento": tag, "scade": "oggi"}
            v = pagina.scrivi(scrive, "testo", testo=d["riassunto"][:pagina.TETTI["testo"]],
                              chiave="riepilogo", **chi)
            scrive.execute("UPDATE voci SET nota=? WHERE id=?", (firma, v["id"]))
            if d["cosa"]:
                pagina.scrivi(scrive, "una_cosa", d["cosa"][:pagina.TETTI["titolo"]],
                              perche=d["perche"][:pagina.TETTI["perche"]],
                              chiave="riepilogo", **chi)
            scrive.commit()
        finally:
            scrive.close()
        return d["riassunto"]
    finally:
        _uno_alla_volta.release()


def scrivi_adesso(lett, lang) -> dict:
    """Il pulsante «Scrivilo adesso»: una chiamata, chiesta da una persona."""
    from . import recap
    from .actions import BadInput
    if not impostazioni()["acceso"]:
        raise BadInput("i riepiloghi sono spenti: accendili nelle Impostazioni")
    dati = recap.collect(lett)
    dati["proposte"] = []
    racconta(lett, dati, recap.impronta(lett, dati["giorno"]), lang, mano=True)
    return stato(lett)
