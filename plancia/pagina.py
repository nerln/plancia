"""Le pagine: quella del giorno, quella di un progetto, quella della settimana.

Una pagina e' un elenco ordinato di BLOCCHI; un blocco ha un tipo e delle VOCI. Le voci
hanno due provenienze:

- dai dati: Plancia le ricava da task, commit, sessioni e trascrizioni ogni volta che la
  pagina si apre. Non si salvano e non chiamano nessun modello: costano zero;
- scritte: da un agente (tool `plancia`, azione=pagina, oppure `plancia pagina scrivi`) o
  da chi usa Plancia. Stanno nella tabella `voci`, dicono chi le ha scritte, quando e
  quando scadono. Una cosa «per oggi» domani non c'e' piu'.

I tipi di blocco:

    una_cosa    la cosa che conta adesso, e perche' (scritta, o la scadenza piu' vicina)
    decisioni   una domanda alla volta, con che cosa succede se la risposta e' si'
    da_provare  cose pronte da guardare o provare, con un collegamento
    scadenze    i task con una data, piu' quelle scritte (`giorni`: quanto avanti guarda)
    mosse       che cosa si e' mosso: commit, sessioni, task chiusi (`ore`: quanto indietro)
    consumi     i token scritti per progetto, e una ripartizione scritta se qualcuno la tiene
    idee        appunti da pesare
    testo       un paragrafo; il riepilogo scritto da un modello finisce qui
    prossimi    il prossimo passo di ogni progetto
    proposte    i suggerimenti che Plancia ricava dai segnali

La stessa voce si scrive una volta e si vede dove serve: se porta un progetto compare
sulla pagina del giorno e su quella del progetto.

Il formato che si esporta e si importa (`plancia pagina esporta`, SCHEMA) e' un oggetto
JSON: `{"schema", "pagina", "titolo", "modello", "blocchi": [...], "voci": [...]}`.
Le voci dai dati non si esportano: sono di chi esporta.
"""

import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, consumo, recapito, store
from .actions import BadInput

SCHEMA = "plancia.pagina/1"

#: i tipi in cui si puo' scrivere, con i campi che accettano oltre a quelli comuni
SCRITTI = {
    "una_cosa": ("perche", "url"),
    "decisioni": ("domanda", "perche", "se_si", "frase", "conferma", "immagine", "alt"),
    "da_provare": ("perche", "url", "immagine", "alt"),
    "scadenze": ("quando", "url"),
    "mosse": ("ora", "url"),
    "consumi": ("totale", "spesi", "limite", "riserva", "parti", "fine", "nota"),
    "idee": ("pesi", "verdetto", "perche"),
    "testo": (),
}
DAI_DATI = ("prossimi", "proposte")
TIPI = tuple(SCRITTI) + DAI_DATI

STATI = ("aperta", "si", "no", "cambia", "fatta", "tolta")
RISPOSTE = ("si", "no", "cambia")
CAMBIATA = "la domanda e' cambiata mentre la leggevi: rileggila, poi rispondi"

MODELLI = {
    "giornata": [
        {"tipo": "una_cosa"}, {"tipo": "testo"}, {"tipo": "decisioni"}, {"tipo": "da_provare"},
        {"tipo": "scadenze", "giorni": 14}, {"tipo": "mosse", "ore": 24}, {"tipo": "consumi"},
        {"tipo": "idee"}, {"tipo": "prossimi"}, {"tipo": "proposte"}],
    "progetto": [
        {"tipo": "una_cosa"}, {"tipo": "testo"}, {"tipo": "decisioni"}, {"tipo": "da_provare"},
        {"tipo": "scadenze", "giorni": 60}, {"tipo": "mosse", "ore": 336}, {"tipo": "consumi"},
        {"tipo": "idee"}],
    "settimana": [
        {"tipo": "testo"}, {"tipo": "mosse", "ore": 168, "per": "progetto"},
        {"tipo": "decisioni", "ore": 168}, {"tipo": "scadenze", "giorni": 21},
        {"tipo": "consumi"}],
}

#: quanto puo' essere lungo ogni campo: una carta si legge in un colpo d'occhio
TETTI = {"titolo": 140, "testo": 1200, "domanda": 160, "perche": 500, "se_si": 260,
         "frase": 300, "alt": 200, "url": 600, "chiave": 80, "autore": 60, "nota": 1000}

_IMMAGINI = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_PESO_IMMAGINE = 12 * 1024 * 1024
_RX_PAGINA = re.compile(r"^(oggi|settimana|progetto:[\w.-]{1,80}|[a-z0-9][a-z0-9-]{0,40})$")

_T = {
    "it": {
        "giorni": ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"),
        "mesi": ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
                 "agosto", "settembre", "ottobre", "novembre", "dicembre"),
        "data": "{g} {n} {m}", "oggi": "oggi", "domani": "domani", "ieri": "ieri",
        "fra": "fra {n} giorni", "scade": "Scade {q}.", "era": "Era per {q}.",
        "nel": "È in {p}.", "prossimo": "È il prossimo passo di {p}.",
        "chiuso": "Chiuso: {t}", "pubblicato": "Pubblicato: {t}",
        "commit": "{n} commit", "commit_1": "1 commit", "chat": "{n} chat", "chat_1": "1 chat",
        "Oggi": "Oggi", "Settimana": "Settimana",
    },
    "en": {
        "giorni": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
        "mesi": ("January", "February", "March", "April", "May", "June", "July", "August",
                 "September", "October", "November", "December"),
        "data": "{g} {n} {m}", "oggi": "today", "domani": "tomorrow", "ieri": "yesterday",
        "fra": "in {n} days", "scade": "Due {q}.", "era": "It was due {q}.",
        "nel": "Part of {p}.", "prossimo": "It is the next step of {p}.",
        "chiuso": "Done: {t}", "pubblicato": "Published: {t}",
        "commit": "{n} commits", "commit_1": "1 commit", "chat": "{n} chats", "chat_1": "1 chat",
        "Oggi": "Today", "Settimana": "Week",
    },
}


def _t(lang):
    return _T["en" if lang == "en" else "it"]


# --------------------------------------------------------------------------
# tempo
# --------------------------------------------------------------------------

def _utc(locale: datetime) -> str:
    """Un istante locale come lo scrive il database."""
    return locale.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _adesso(adesso=None) -> datetime:
    return (adesso or datetime.now()).astimezone()


def _mezzanotte(adesso: datetime, giorni=0) -> datetime:
    """L'inizio del giorno di `adesso`, spostato di `giorni`. Passa dalla data e non da un
    `timedelta` sull'istante: nei giorni del cambio d'ora sbaglierebbe di un'ora."""
    d = (adesso.date() + timedelta(days=giorni))
    return datetime(d.year, d.month, d.day).astimezone()


def scadenza_voce(quando, adesso=None):
    """Quando una voce smette di vedersi: "oggi", "domani", "mai", una data (compresa,
    fino alla fine di quel giorno) o un istante ISO. Torna una stringa UTC, o None."""
    ora = _adesso(adesso)
    q = str(quando or "").strip().lower()
    if q in ("", "mai", "never"):
        return None
    if q in ("oggi", "today"):
        return _utc(_mezzanotte(ora, 1))
    if q in ("domani", "tomorrow"):
        return _utc(_mezzanotte(ora, 2))
    try:
        if len(q) == 10:
            g = datetime.strptime(q, "%Y-%m-%d")
            return _utc((g + timedelta(days=1)).astimezone())
        return _utc(datetime.fromisoformat(q.upper().replace("Z", "+00:00")).astimezone())
    except ValueError:
        raise BadInput(f"scadenza non valida: {quando!r}. Usa oggi, domani, mai, "
                       "AAAA-MM-GG o un istante ISO")


def _data_detta(giorno: str, oggi: str, lang) -> str:
    """"domenica 3 gennaio, fra 8 giorni", "domani", "ieri"."""
    t = _t(lang)
    g, o = (datetime.strptime(x[:10], "%Y-%m-%d") for x in (giorno, oggi))
    n = (g - o).days
    if n in (0, 1, -1):
        return t[{0: "oggi", 1: "domani", -1: "ieri"}[n]]
    detta = t["data"].format(g=t["giorni"][g.weekday()], n=g.day, m=t["mesi"][g.month - 1])
    return detta + (", " + t["fra"].format(n=n) if 1 < n < 60 else "")


# --------------------------------------------------------------------------
# quello che non deve comparire
# --------------------------------------------------------------------------

def parole_escluse() -> list:
    grezze = config.load_config().get("parole_escluse")
    if not isinstance(grezze, list):
        return []
    return [p.strip().casefold() for p in grezze if isinstance(p, str) and p.strip()]


def _vietata(vietate: list, *pezzi) -> bool:
    """Uno di questi testi contiene una parola che non deve comparire?"""
    if not vietate:
        return False
    tutto = "\n".join(p if isinstance(p, str) else json.dumps(p, ensure_ascii=False)
                      for p in pezzi if p).casefold()
    return any(p in tutto for p in vietate)


# --------------------------------------------------------------------------
# scrivere
# --------------------------------------------------------------------------

def _pagina_valida(pagina) -> str:
    p = str(pagina or "oggi").strip().lower()
    if not _RX_PAGINA.match(p):
        raise BadInput(f"pagina non valida: {pagina!r}. Usa oggi, settimana, "
                       "progetto:<chiave> o un nome semplice")
    return p


def _campo(nome: str, valore) -> str:
    testo = " ".join(str(valore or "").split()) if nome not in ("testo", "nota") \
        else str(valore or "").strip()
    tetto = TETTI.get(nome)
    if tetto and len(testo) > tetto:
        raise BadInput(f"{nome} e' lungo {len(testo)} caratteri, il massimo e' {tetto}: "
                       "accorcialo, sulla pagina si legge in un colpo d'occhio")
    return testo


def _url(valore) -> str:
    u = _campo("url", valore)
    if u and not re.match(r"^(https?|plancia|claude)://\S+$", u):
        raise BadInput("url: servono http://, https://, claude:// o plancia://")
    return u


def cartella_immagini() -> Path:
    return config.DATA_DIR / "pagina"


def _immagine(percorso) -> str:
    """Copia l'immagine fra i dati di Plancia e torna il nome del file. La pagina serve
    solo quella copia: l'originale puo' sparire, e nessuna richiesta puo' far leggere al
    server un altro file del computer."""
    from . import esclusi
    p = Path(os.path.expanduser(str(percorso)))
    if not p.is_absolute() or not p.is_file():
        raise BadInput(f"immagine: serve il percorso assoluto di un file che c'e' ({percorso})")
    if p.suffix.lower() not in _IMMAGINI:
        raise BadInput("immagine: jpg, png, webp o gif")
    if p.stat().st_size > _PESO_IMMAGINE:
        raise BadInput("immagine: al massimo 12 MB")
    escl = esclusi.carica()
    if esclusi.configurato(escl) and esclusi.percorso_escluso(str(p), escl):
        raise BadInput("immagine: sta in una cartella privata, esclusa da Plancia")
    dati = p.read_bytes()
    nome = hashlib.sha256(dati).hexdigest()[:20] + p.suffix.lower()
    cartella = cartella_immagini()
    cartella.mkdir(parents=True, exist_ok=True)
    if not (cartella / nome).exists():
        (cartella / nome).write_bytes(dati)
    return nome


def _numero(nome, valore, massimo=None):
    try:
        n = float(valore)
    except (TypeError, ValueError):
        raise BadInput(f"{nome}: serve un numero, non {valore!r}")
    if n < 0 or (massimo is not None and n > massimo):
        raise BadInput(f"{nome}: fra 0 e {massimo if massimo is not None else 'quanto vuoi'}")
    return int(n) if n == int(n) else n


def _dati(tipo: str, campi: dict) -> dict:
    """I campi propri del tipo, controllati. Un campo che il tipo non ha e' un errore, non
    un silenzio: chi scrive deve sapere che non si vedra'."""
    fuori = {}
    for nome, valore in campi.items():
        if valore is None:
            continue
        if nome not in SCRITTI[tipo]:
            raise BadInput(f"{tipo} non ha il campo '{nome}'. Ha: "
                           + ", ".join(("titolo", "testo") + SCRITTI[tipo]))
        if nome == "immagine":
            fuori[nome] = _immagine(valore) if valore else ""
        elif nome == "url":
            fuori[nome] = _url(valore)
        elif nome == "conferma":
            fuori[nome] = bool(valore)
        elif nome in ("totale", "spesi", "limite", "riserva"):
            fuori[nome] = _numero(nome, valore)
        elif nome == "pesi":
            if not isinstance(valore, dict) or len(valore) > 5:
                raise BadInput("pesi: un oggetto {nome: 0-3}, al massimo cinque")
            fuori[nome] = {_campo("autore", k): _numero(k, v, 3) for k, v in valore.items()}
        elif nome == "parti":
            if not isinstance(valore, list) or len(valore) > 60:
                raise BadInput("parti: una lista di {nome, spesi, tetto}")
            fuori[nome] = [{"nome": _campo("autore", x.get("nome")),
                            "spesi": _numero("spesi", x.get("spesi", 0)),
                            "tetto": _numero("tetto", x.get("tetto", 0))}
                           for x in valore if isinstance(x, dict)]
        elif nome == "quando":
            if not re.match(r"^\d{4}-\d\d-\d\d$", str(valore)):
                raise BadInput("quando: AAAA-MM-GG")
            fuori[nome] = str(valore)
        elif nome == "ora":
            if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(valore)):
                raise BadInput("ora: HH:MM")
            fuori[nome] = str(valore)
        else:
            fuori[nome] = _campo(nome, valore)
    return fuori


def scrivi(conn, tipo, titolo="", testo="", pagina="oggi", chiave=None, project_id=None,
           ordine=None, scade=None, autore="", rispondi_a="", sessione="", agente="",
           cwd="", compartimento="", adesso=None, **campi) -> dict:
    """Scrive una voce, o riscrive quella con la stessa chiave.

    La chiave (di serie il titolo) dice quando due voci sono la stessa: chi aggiorna una
    decisione non ne crea una seconda. Riscrivere una decisione gia' risposta con la stessa
    domanda non la riapre; con una domanda o un «se si'» diversi e' un'altra domanda. Una
    decisione e' di chi l'ha chiesta: due chat con lo stesso titolo ne hanno una a testa."""
    tipo = str(tipo or "").strip().lower()
    if tipo not in SCRITTI:
        raise BadInput(f"tipo non valido: {tipo!r}. Si scrive in: {', '.join(SCRITTI)}")
    pagina = _pagina_valida(pagina)
    titolo, testo = _campo("titolo", titolo), _campo("testo", testo)
    dati = _dati(tipo, campi)
    if tipo == "decisioni":
        titolo = titolo or dati.get("domanda", "")[:TETTI["titolo"]]
        if not dati.get("domanda") or not dati.get("se_si"):
            raise BadInput("una decisione vuole 'domanda' e 'se_si' (che cosa succede, "
                           "esattamente, con un si')")
    elif tipo == "consumi":
        titolo = titolo or "Consumi"
    elif not titolo and not testo:
        raise BadInput("serve un titolo")
    if tipo == "scadenze" and not dati.get("quando"):
        raise BadInput("una scadenza vuole 'quando' (AAAA-MM-GG)")
    if rispondi_a and not (recapito._CASELLA.match(rispondi_a)):
        raise BadInput("rispondi_a: il nome di una casella o l'id di una sessione")
    chiave = store.slugify(_campo("chiave", chiave) or titolo or testo[:60])[:TETTI["chiave"]]
    ora = _adesso(adesso)
    if scade is None and tipo in ("una_cosa", "testo", "consumi"):
        scade = "oggi"   # vale per la giornata in cui e' stata scritta
    scade_at = scadenza_voce(scade, ora)
    ts = _utc(ora)
    con_chiave = lambda c: conn.execute(
        "SELECT * FROM voci WHERE pagina=? AND tipo=? AND chiave=? AND compartimento=?",
        (pagina, tipo, c, compartimento)).fetchone()
    vecchia = con_chiave(chiave)
    if tipo == "decisioni" and vecchia and vecchia["sessione"] != (sessione or ""):
        chiave = "%s-%s" % (chiave[:TETTI["chiave"] - 9],
                            hashlib.sha256((sessione or "").encode()).hexdigest()[:8])
        vecchia = con_chiave(chiave)
    valori = {"titolo": titolo, "testo": testo, "dati": json.dumps(dati, ensure_ascii=False),
              "autore": _campo("autore", autore), "agente": agente or "", "cwd": cwd or "",
              "sessione": sessione or "", "rispondi_a": rispondi_a or "",
              "project_id": project_id, "scade_at": scade_at, "aggiornata_at": ts}
    if ordine is not None:
        valori["ordine"] = float(ordine)
    if vecchia:
        prima = store.jloads(vecchia["dati"], {})
        if vecchia["stato"] == "tolta" or any(
                prima.get(k) != dati.get(k) for k in ("domanda", "se_si")):
            valori.update(stato="aperta", nota="", risposta_at=None, recapito="",
                          recapito_at=None, recapito_nota="")
        conn.execute("UPDATE voci SET %s WHERE id=?" % ", ".join(f"{k}=?" for k in valori),
                     list(valori.values()) + [vecchia["id"]])
        vid = vecchia["id"]
    else:
        valori.update(pagina=pagina, tipo=tipo, chiave=chiave, compartimento=compartimento,
                      creata_at=ts)
        vid = conn.execute("INSERT INTO voci(%s) VALUES(%s)" % (
            ", ".join(valori), ",".join("?" * len(valori))), list(valori.values())).lastrowid
    conn.commit()
    return voce(conn, vid)


def firma(conn, s: dict) -> str:
    """Il nome di chi scrive: il titolo della sua chat, o quello dell'agente."""
    r = conn.execute("SELECT title FROM sessions WHERE session_id=?",
                     ((s or {}).get("session_id") or "",)).fetchone()
    titolo = " ".join((r["title"] or "").split()) if r else ""
    return titolo[:TETTI["autore"]] or ("Codex" if (s or {}).get("agent") == "codex" else "Claude")


def _riga(r) -> dict:
    v = dict(r)
    v["dati"] = store.jloads(v["dati"], {})
    return v


def voce(conn, vid) -> dict:
    r = conn.execute(
        "SELECT v.*, p.key AS progetto, p.name AS progetto_nome FROM voci v "
        "LEFT JOIN projects p ON p.id=v.project_id WHERE v.id=?", (vid,)).fetchone()
    return _riga(r) if r else None


def segna(conn, vid, stato) -> dict:
    """Toglie una voce, la segna fatta o la riapre. Le decisioni si rispondono."""
    v = voce(conn, vid)
    if not v:
        raise BadInput(f"voce {vid} inesistente")
    if stato not in ("aperta", "fatta", "tolta"):
        raise BadInput("stato: aperta, fatta o tolta")
    conn.execute("UPDATE voci SET stato=?, aggiornata_at=? WHERE id=?",
                 (stato, store.now(), vid))
    conn.commit()
    return voce(conn, vid)


def impronta(v: dict) -> str:
    """Che cosa si accetta con un si': la domanda, che cosa succede e a chi arriva."""
    d = v["dati"]
    return hashlib.sha256(json.dumps(
        [d.get("domanda"), d.get("se_si"), d.get("frase"), v["rispondi_a"], v["sessione"]],
        ensure_ascii=False).encode()).hexdigest()[:16]


def rispondi(conn, vid, risposta, nota="", subito=False, vista=None) -> dict:
    """Salva la risposta a una decisione. Parte da sola dopo `recapito.FINESTRA` secondi
    (la manda il server), o subito con `subito` (il comando da terminale, che esce).

    `vista` e' l'`impronta` della carta che si aveva davanti: se intanto chi chiede ha
    riscritto la domanda, il si' dato a quella di prima non vale per quella nuova."""
    com_era = conn.execute("SELECT aggiornata_at, dati FROM voci WHERE id=?", (vid,)).fetchone()
    v = voce(conn, vid)
    if not v or v["tipo"] != "decisioni":
        raise BadInput(f"decisione {vid} inesistente")
    if risposta not in RISPOSTE:
        raise BadInput("risposta: si, no o cambia")
    nota = _campo("nota", nota)
    if risposta == "cambia" and not nota:
        raise BadInput("che cosa cambio? Serve una nota")
    if v["stato"] != "aperta":
        raise BadInput("a questa hai gia' risposto: annulla la risposta, poi ridalla")
    if vista is not None and vista != impronta(v):
        raise BadInput(CAMBIATA)
    presa = conn.execute(
        "UPDATE voci SET stato=?, nota=?, risposta_at=?, recapito='in partenza', "
        "recapito_at=?, recapito_nota='' WHERE id=? AND stato='aperta' AND aggiornata_at=? "
        "AND dati=?", (risposta, nota, store.now(),
                       recapito.fra(0 if subito else recapito.FINESTRA), vid,
                       *com_era)).rowcount
    conn.commit()
    if not presa:
        raise BadInput(CAMBIATA)
    if subito:
        recapito.parti(conn, adesso=recapito.fra(1), solo=vid)
    return voce(conn, vid)


def annulla(conn, vid) -> dict:
    """Riapre una decisione. Se la risposta era gia' arrivata, manda anche il ritiro; se sta
    partendo proprio adesso il ritiro lo manda chi la sta mandando (`recapito.parti`)."""
    from . import recap
    recapito.raccogli(conn)
    for _ in range(5):
        v = voce(conn, vid)
        if not v or v["stato"] not in RISPOSTE:
            raise BadInput("niente da annullare")
        # vale solo se la risposta e' ancora dove l'ho vista
        fatta = conn.execute(
            "UPDATE voci SET stato='aperta', nota='', risposta_at=NULL, recapito='', "
            "recapito_at=NULL, recapito_nota='' WHERE id=? AND recapito=?",
            (vid, v["recapito"])).rowcount
        conn.commit()
        if fatta:
            recapito.richiama(conn, v, v["recapito"], recap.lang_or_default())
            return voce(conn, vid)
    raise BadInput("la risposta sta partendo: riprova fra un momento")


def risposte(conn, sessione, scrivi_su=None) -> list:
    """Le risposte alle domande di una sessione. Chi le legge le ha ricevute: con
    `scrivi_su` (la connessione che puo' scrivere) quelle in attesa di questa sessione si
    segnano consegnate, e l'hook non gliele ridice. Codex non ha hook, le legge solo cosi'.
    Una risposta che si puo' ancora annullare non si vede."""
    fuori = []
    for r in conn.execute(
            "SELECT * FROM voci WHERE tipo='decisioni' AND sessione=? AND sessione<>'' "
            "AND stato IN ('si','no','cambia') AND recapito<>'in partenza' "
            "ORDER BY risposta_at", (sessione,)).fetchall():
        v = _riga(r)
        if scrivi_su is not None and v["recapito"] == "in attesa" \
                and recapito.destino(conn, v)["sessione"] == sessione:
            recapito.togli(sessione, v)
            scrivi_su.execute("UPDATE voci SET recapito='consegnata', recapito_at=? WHERE id=? "
                              "AND recapito='in attesa'", (store.now(), v["id"]))
            scrivi_su.commit()
        fuori.append({"id": v["id"], "titolo": v["titolo"], "domanda": v["dati"].get("domanda"),
                      "risposta": v["stato"], "nota": v["nota"], "quando": v["risposta_at"]})
    return fuori


# --------------------------------------------------------------------------
# le voci dai dati
# --------------------------------------------------------------------------

def _progetti(conn, chiave):
    """L'id del progetto e quelli dei suoi figli: la pagina di un'area li raccoglie."""
    r = conn.execute("SELECT * FROM projects WHERE key=?", (chiave,)).fetchone()
    if not r:
        raise BadInput(f"progetto '{chiave}' inesistente")
    return r, [r["id"]] + [f["id"] for f in conn.execute(
        "SELECT id FROM projects WHERE parent_id=?", (r["id"],))]


def _solo(progetti, colonna):
    if not progetti:
        return "", []
    return " AND %s IN (%s)" % (colonna, ",".join("?" * len(progetti))), list(progetti)


def _taglia(testo, massimo=150) -> str:
    testo = " ".join((testo or "").split())
    return testo if len(testo) <= massimo else testo[:massimo].rsplit(" ", 1)[0].rstrip(",;:. ") + "…"


def corto(nome) -> str:
    """Il nome di un progetto in una riga della pagina: di un nome lungo coi due punti
    ("Tesi: il titolo di lavoro di marzo") basta quello che c'e' prima."""
    nome = nome or ""
    return nome.split(":")[0].strip() if len(nome) > 28 and ":" in nome[2:] else nome


def _scadenze(conn, b, adesso, lang, progetti, vietate) -> dict:
    """I task con una data: i prossimi, quelli in ritardo da poco, e quanti sono vecchi.
    Un task scaduto da due settimane non e' piu' una scadenza, e' un task da rivedere: si
    conta e basta, o l'elenco diventa un cimitero e nessuno lo guarda."""
    oggi = adesso.strftime("%Y-%m-%d")
    fino = (adesso + timedelta(days=int(b.get("giorni") or 14))).strftime("%Y-%m-%d")
    da = (adesso - timedelta(days=14)).strftime("%Y-%m-%d")
    dove, valori = _solo(progetti, "t.project_id")
    voci, vecchie = [], 0
    for r in conn.execute(
            "SELECT t.id, t.title, t.due, t.cwd, t.priority, p.key, p.name FROM tasks t "
            "LEFT JOIN projects p ON p.id=t.project_id WHERE t.due IS NOT NULL AND t.due<>'' "
            "AND t.status IN ('aperto','in corso','bloccato') AND substr(t.due,1,10)<=? "
            f"AND (p.hidden IS NULL OR p.hidden=0){dove} ORDER BY t.due, t.priority",
            [fino] + valori).fetchall():
        if _vietata(vietate, r["title"], r["cwd"], r["name"]):
            continue
        g = r["due"][:10]
        if g < da:
            vecchie += 1
            continue
        voci.append({"titolo": _taglia(r["title"]), "quando": g, "ritardo": g < oggi,
                     "detta": _data_detta(g, oggi, lang), "task": r["id"],
                     "progetto": r["key"], "progetto_nome": corto(r["name"])})
    return {"voci": voci, "vecchie": vecchie}


_RX_ETICHETTA = re.compile(r"^(\[[^\]]{1,40}\]|(feat|fix|docs?|chore|refactor|tests?|style|perf|"
                           r"build|ci|revert)(\([^)]*\))?!?:)\s*", re.I)
_RX_RUMORE = re.compile(r"^(merge |build [0-9a-f]{7}|bump version|wip\b)", re.I)


def _contenitori(conn) -> set:
    """Gli id dei progetti nati da un contenitore (`~/dev`, il Drive): dire "dev" accanto a
    una chat non dice niente, meglio il nome del repo o nessun nome."""
    from . import attribuzione
    dove = set(attribuzione.contenitori_avviso())
    return {r["project_id"] for r in conn.execute(
        "SELECT project_id, value FROM project_links WHERE kind='path'")
        if os.path.normpath(r["value"] or "") in dove}


def _mosse(conn, b, adesso, lang, progetti, vietate) -> dict:
    """Che cosa si e' mosso nelle ultime `ore`: una riga per progetto con i suoi commit,
    una per ogni chat che ha lavorato senza lasciarne, i task chiusi, i post usciti e le
    pietre miliari. Il piu' recente per primo."""
    t = _t(lang)
    ore = int(b.get("ore") or 24)
    da = _utc(adesso - timedelta(hours=ore))
    fuori, gruppi, contenitori = [], {}, _contenitori(conn)
    dove, valori = _solo(progetti, "r.project_id")
    for r in conn.execute(
            "SELECT c.repo, c.message, c.date, r.local_path, p.key, p.name, p.id AS pid "
            "FROM commits c LEFT JOIN repos r ON r.name=c.repo "
            "LEFT JOIN projects p ON p.id=r.project_id WHERE c.date>=? "
            f"AND (p.hidden IS NULL OR p.hidden=0){dove} ORDER BY c.date DESC",
            [da] + valori).fetchall():
        prima_riga = (r["message"] or "").strip().split("\n")[0]
        if _vietata(vietate, r["message"], r["repo"], r["local_path"], r["name"]) \
                or _RX_RUMORE.match(prima_riga):
            continue
        g = gruppi.setdefault(r["repo"], {
            "ts": r["date"], "titolo": _taglia(_RX_ETICHETTA.sub("", prima_riga)),
            "progetto": r["key"], "commit": 0, "chat": 0,
            "progetto_nome": r["repo"] if r["pid"] in contenitori else corto(r["name"]) or r["repo"],
            "_pid": r["pid"]})
        g["commit"] += 1
    con_commit = {g["_pid"] for g in gruppi.values() if g["_pid"]} - contenitori

    dove, valori = _solo(progetti, "s.project_id")
    chat = {}
    for r in conn.execute(
            "SELECT s.session_id, s.title, s.ended_at, s.cwd, s.dir_dedotta, s.radici_toccate, "
            "s.project_id, p.key, p.name FROM sessions s LEFT JOIN projects p ON p.id=s.project_id "
            f"WHERE s.ended_at>=? AND {store.visibile()}{dove} ORDER BY s.ended_at DESC",
            [da] + valori).fetchall():
        if _vietata(vietate, r["title"], r["cwd"], r["dir_dedotta"], r["radici_toccate"], r["name"]):
            continue
        if r["project_id"] in con_commit:
            chat[r["project_id"]] = chat.get(r["project_id"], 0) + 1
        elif r["title"]:
            fuori.append({"ts": r["ended_at"], "titolo": _taglia(r["title"]), "sessione":
                          r["session_id"], "progetto": r["key"], "tipo": "chat",
                          "progetto_nome": "" if r["project_id"] in contenitori else corto(r["name"])})
    for g in gruppi.values():
        pid = g.pop("_pid")
        n = 0 if pid in contenitori else chat.pop(pid, 0)
        dettagli = [t["commit_1"] if g["commit"] == 1 else t["commit"].format(n=g["commit"])]
        if n:
            g["chat"] = n
            dettagli.append(t["chat_1"] if n == 1 else t["chat"].format(n=n))
        fuori.append(dict(g, dettaglio=", ".join(dettagli), tipo="commit"))

    dove, valori = _solo(progetti, "t.project_id")
    for r in conn.execute(
            "SELECT t.id, t.title, t.done_at, t.cwd, p.key, p.name FROM tasks t "
            "LEFT JOIN projects p ON p.id=t.project_id WHERE t.done_at>=? "
            f"AND (p.hidden IS NULL OR p.hidden=0){dove}", [da] + valori).fetchall():
        if not _vietata(vietate, r["title"], r["cwd"], r["name"]):
            fuori.append({"ts": r["done_at"], "titolo": t["chiuso"].format(t=_taglia(r["title"])),
                          "task": r["id"], "progetto": r["key"], "progetto_nome": r["name"],
                          "tipo": "task"})
    dove, valori = _solo(progetti, "e.project_id")
    for r in conn.execute(
            "SELECT e.ts, e.title, e.detail, p.key, p.name FROM events e "
            "LEFT JOIN projects p ON p.id=e.project_id WHERE e.ts>=? AND e.kind IN "
            f"('milestone','decisione') AND {store.visibile('e')}{dove}", [da] + valori).fetchall():
        if not _vietata(vietate, r["title"], r["detail"], r["name"]):
            fuori.append({"ts": r["ts"], "titolo": _taglia(r["title"]), "progetto": r["key"],
                          "progetto_nome": r["name"], "tipo": "nota"})
    dove, valori = _solo(progetti, "o.project_id")
    for r in conn.execute(
            "SELECT o.text, o.url, o.published_at, p.key, p.name FROM posts o "
            f"LEFT JOIN projects p ON p.id=o.project_id WHERE o.published_at>=?{dove}",
            [da] + valori).fetchall():
        if not _vietata(vietate, r["text"], r["name"]):
            fuori.append({"ts": r["published_at"], "titolo": t["pubblicato"].format(
                t=_taglia(r["text"], 100)), "url": r["url"], "progetto": r["key"],
                "progetto_nome": r["name"], "tipo": "post"})
    return {"voci": fuori, "ore": ore}


def _una_cosa(conn, adesso, lang, progetti, vietate):
    """La cosa di adesso senza un modello: la scadenza importante piu' vicina, altrimenti
    il prossimo passo del progetto in cima."""
    t, oggi = _t(lang), adesso.strftime("%Y-%m-%d")
    dove, valori = _solo(progetti, "t.project_id")
    for r in conn.execute(
            "SELECT t.id, t.title, t.due, t.cwd, p.key, p.name FROM tasks t "
            "LEFT JOIN projects p ON p.id=t.project_id WHERE t.priority=1 AND "
            "t.status IN ('aperto','in corso','bloccato') AND substr(t.due,1,10) BETWEEN ? AND ? "
            f"AND (p.hidden IS NULL OR p.hidden=0){dove} ORDER BY t.due, t.id",
            [(adesso - timedelta(days=3)).strftime("%Y-%m-%d"),
             (adesso + timedelta(days=14)).strftime("%Y-%m-%d")] + valori).fetchall():
        if _vietata(vietate, r["title"], r["cwd"], r["name"]):
            continue
        g = r["due"][:10]
        perche = t["scade" if g >= oggi else "era"].format(q=_data_detta(g, oggi, lang))
        if r["name"] and not progetti:
            perche += " " + t["nel"].format(p=corto(r["name"]))
        return {"titolo": _taglia(r["title"], 140), "perche": perche, "task": r["id"],
                "progetto": r["key"], "progetto_nome": r["name"]}
    dove, valori = _solo(progetti, "p.id")
    for r in conn.execute(
            "SELECT p.key, p.name, p.next_action FROM projects p WHERE p.status='attivo' AND "
            f"p.hidden=0 AND p.next_action<>''{dove} "
            "ORDER BY p.pinned DESC, p.priority, p.last_activity DESC LIMIT 20", valori).fetchall():
        if _vietata(vietate, r["next_action"], r["name"]):
            continue
        return {"titolo": _taglia(r["next_action"], 140),
                "perche": t["prossimo"].format(p=corto(r["name"])),
                "progetto": r["key"], "progetto_nome": r["name"]}
    return None


# --------------------------------------------------------------------------
# comporre
# --------------------------------------------------------------------------

def _definizione(conn, chiave):
    """`(modello, titolo, blocchi, riga)` di una pagina: quella salvata, o il modello."""
    r = conn.execute("SELECT * FROM pagine WHERE chiave=?", (chiave,)).fetchone()
    if r:
        blocchi = [b for b in store.jloads(r["blocchi"], []) if b.get("tipo") in TIPI]
        return r["modello"], r["titolo"], blocchi or MODELLI.get(r["modello"], []), r
    modello = ("progetto" if chiave.startswith("progetto:")
               else "settimana" if chiave == "settimana" else "giornata")
    return modello, "", MODELLI[modello], None


def _pubblica(conn, v: dict, con_destino=False) -> dict:
    """Una voce scritta come la vede chi legge la pagina."""
    d = dict(v["dati"])
    if d.get("immagine"):
        d["immagine"] = f"/api/pagina/immagine/{v['id']}{Path(d['immagine']).suffix}"
    fuori = {"id": v["id"], "chiave": v["chiave"], "titolo": v["titolo"], "testo": v["testo"],
             "autore": v["autore"], "scritta": v["aggiornata_at"], "scade": v["scade_at"],
             "stato": v["stato"], "ordine": v["ordine"], "progetto": v.get("progetto"),
             "progetto_nome": corto(v.get("progetto_nome")), **d}
    if v["tipo"] == "decisioni":
        fuori.update(nota=v["nota"], risposta_il=v["risposta_at"], recapito=v["recapito"],
                     impronta=impronta(v))
        if con_destino:
            fuori["destino"] = recapito.destino(conn, v)
    return fuori


def _scritte(conn, chiave, adesso, progetti, vietate) -> dict:
    """Le voci scritte che valgono adesso, per tipo. Una pagina di progetto prende anche
    quelle scritte altrove che portano quel progetto; la settimana, quelle del giorno."""
    ts = _utc(adesso)
    if progetti:
        dove, valori = _solo(progetti, "v.project_id")
        dove, valori = "(v.pagina=? OR (1=1%s))" % dove, [chiave] + valori
    elif chiave == "settimana":
        dove, valori = "v.pagina IN ('settimana','oggi')", []
    else:
        dove, valori = "v.pagina=?", [chiave]
    fuori = {}
    for r in conn.execute(
            "SELECT v.*, p.key AS progetto, p.name AS progetto_nome FROM voci v "
            f"LEFT JOIN projects p ON p.id=v.project_id WHERE {dove} AND v.stato<>'tolta' "
            "AND (v.scade_at IS NULL OR v.scade_at>? OR v.stato IN ('si','no','cambia')) "
            "ORDER BY v.ordine, v.creata_at, v.id", valori + [ts]).fetchall():
        v = _riga(r)
        if not _vietata(vietate, v["titolo"], v["testo"], v["dati"], v["nota"], v["cwd"],
                        v["progetto_nome"], v["autore"]):
            fuori.setdefault(v["tipo"], []).append(v)
    return fuori


def _con_ora(v: dict) -> dict:
    """Una mossa scritta porta l'ora in cui e' successa, se chi l'ha scritta la sa."""
    p = {k: v.get(k) for k in ("id", "titolo", "testo", "autore", "progetto", "progetto_nome",
                               "url")}
    ts = v["scritta"]
    if v.get("ora"):
        giorno = datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=timezone.utc).astimezone()
        h, m = (int(x) for x in v["ora"].split(":"))
        detta = giorno.replace(hour=h, minute=m, second=0)
        if detta > giorno + timedelta(hours=1):
            detta -= timedelta(days=1)    # scritta dopo mezzanotte su una cosa di ieri sera
        ts = _utc(detta)
    return dict(p, ts=ts, tipo="scritta")


def componi(conn, pagina="oggi", lang="it", adesso=None) -> dict:
    """La pagina com'e' adesso. `conn` e' la connessione di chi guarda: con i compartimenti
    ha gia' le viste che nascondono gli altri. Non chiama nessun modello."""
    from . import riepiloghi
    chiave = _pagina_valida(pagina)
    ora, vietate = _adesso(adesso), parole_escluse()
    progetti, riga_progetto = None, None
    if chiave.startswith("progetto:"):
        riga_progetto, progetti = _progetti(conn, chiave.split(":", 1)[1])
    modello, titolo, definizione, salvata = _definizione(conn, chiave)
    scritte = _scritte(conn, chiave, ora, progetti, vietate)
    acceso = riepiloghi.impostazioni()["acceso"]
    # una frase del modello vale finche' l'interruttore e' acceso: spento, non resta in giro
    for tipo in ("una_cosa", "testo"):
        if not acceso and tipo in scritte:
            scritte[tipo] = [v for v in scritte[tipo] if v["agente"] != riepiloghi.AGENTE]
    blocchi = []
    for b in definizione:
        tipo = b["tipo"]
        mie = scritte.get(tipo, [])
        blocco = {"tipo": tipo, "titolo": b.get("titolo", ""), "fonte": "scritta", "voci": []}
        if tipo == "una_cosa":
            # chi l'ha scritta a mano vince sul modello, il modello sui dati
            mie = sorted(mie, key=lambda v: (v["agente"] != riepiloghi.AGENTE, v["aggiornata_at"]))
            if mie:
                blocco["voci"] = [_pubblica(conn, mie[-1])]
                blocco["fonte"] = "modello" if mie[-1]["agente"] == riepiloghi.AGENTE else "scritta"
            else:
                una = _una_cosa(conn, ora, lang, progetti, vietate)
                blocco.update(fonte="dati", voci=[una] if una else [])
        elif tipo == "decisioni":
            da = _utc(ora - timedelta(hours=int(b["ore"]))) if b.get("ore") else _utc(_mezzanotte(ora))
            aperte = [v for v in mie if v["stato"] == "aperta"]
            blocco["voci"] = [_pubblica(conn, v, True) for v in aperte]
            blocco["risposte"] = [_pubblica(conn, v) for v in sorted(
                (v for v in mie if v["stato"] in RISPOSTE and (v["risposta_at"] or "") >= da),
                key=lambda v: v["risposta_at"], reverse=True)]
        elif tipo == "scadenze":
            d = _scadenze(conn, b, ora, lang, progetti, vietate)
            oggi = ora.strftime("%Y-%m-%d")
            for v in mie:
                p = _pubblica(conn, v)
                if v["stato"] == "aperta":
                    d["voci"].append(dict(p, ritardo=p["quando"] < oggi,
                                          detta=_data_detta(p["quando"], oggi, lang)))
            d["voci"].sort(key=lambda x: x["quando"])
            blocco.update(d, fonte="mista" if mie else "dati", giorni=int(b.get("giorni") or 14))
        elif tipo == "mosse":
            d = _mosse(conn, b, ora, lang, progetti, vietate)
            da = _utc(ora - timedelta(hours=d["ore"]))
            dentro = [m for m in (_con_ora(_pubblica(conn, v)) for v in mie) if m["ts"] >= da]
            d["voci"] = sorted(d["voci"] + dentro, key=lambda x: x["ts"], reverse=True)
            blocco.update(d, fonte="mista" if dentro else "dati")
        elif tipo == "consumi":
            blocco.update(consumo.settimana(conn, ora.replace(tzinfo=None), progetti),
                          fonte="mista" if mie else "dati",
                          voci=[_pubblica(conn, mie[-1])] if mie else [])
            blocco["chat"] = [c for c in blocco["chat"] if not _vietata(
                vietate, c["titolo"], c.pop("cwd"), c["progetto_nome"])]
        elif tipo in DAI_DATI:
            blocco["fonte"] = "dati"    # la dashboard li chiede a chi li sa gia' fare
        else:
            if tipo == "testo":
                mie = mie[-3:]
                if mie and mie[-1]["agente"] == riepiloghi.AGENTE:
                    blocco["fonte"] = "modello"
            blocco["voci"] = [_pubblica(conn, v) for v in mie if v["stato"] == "aperta"]
        blocchi.append(blocco)
    t = _t(lang)
    return {"schema": SCHEMA, "pagina": chiave, "modello": modello,
            "titolo": titolo or (riga_progetto["name"] if riga_progetto
                                 else t["Settimana"] if chiave == "settimana"
                                 else t["Oggi"] if chiave == "oggi" else chiave),
            "progetto": riga_progetto["key"] if riga_progetto else None,
            "quando": _utc(ora), "cambiata": bool(salvata), "blocchi": blocchi,
            "riepiloghi": riepiloghi.stato(conn)}


_NOMI = {"una_cosa": "La cosa di adesso", "decisioni": "Decisioni", "da_provare": "Da provare",
         "scadenze": "Scadenze", "mosse": "Si è mosso", "consumi": "Consumi", "idee": "Idee",
         "testo": "Riepilogo"}


def in_testo(d: dict) -> str:
    """La pagina per un terminale."""
    righe = [d["titolo"]]
    for b in d["blocchi"]:
        if b["tipo"] in DAI_DATI or not (b["voci"] or b.get("totale")):
            continue
        righe += ["", b["titolo"] or _NOMI[b["tipo"]]]
        for v in b["voci"][:12]:
            numero = f"{v['id']}. " if v.get("id") else ""
            riga = v.get("domanda") or v.get("titolo") or v.get("testo") or ""
            coda = v.get("detta") or v.get("perche") or v.get("dettaglio") or ""
            righe.append(f"  {numero}{riga}" + (f"  ({coda})" if coda else ""))
            if v.get("se_si"):
                righe.append(f"      con un sì: {v['se_si']}")
        if b["tipo"] == "consumi" and b.get("totale"):
            righe.append(f"  {b['totale']} token scritti in sette giorni, {b['oggi']} oggi")
    return "\n".join(righe)


def _ricordo(pagina, lang, compartimento):
    """Il file dell'ultima pagina composta, e la firma delle impostazioni che decidono che
    cosa si puo' vedere: se cambiano, quella pagina non si mostra piu' nemmeno un istante."""
    cfg = config.load_config()
    firma = json.dumps([cfg.get(k) for k in ("parole_escluse", "cartelle_escluse",
                                             "sessioni_escluse", "compartimenti", "riepiloghi")],
                       sort_keys=True, ensure_ascii=False)
    nome = hashlib.sha256(f"{pagina}|{lang}|{compartimento}".encode("utf-8")).hexdigest()[:16]
    return config.DATA_DIR / "cache" / f"pagina-{nome}.json", hashlib.sha256(
        firma.encode("utf-8")).hexdigest()


def ricorda(d: dict, lang, compartimento="") -> None:
    """Tiene l'ultima pagina composta: chi apre la dashboard la vede subito, mentre quella
    nuova si prepara. Non solleva: e' una comodita'."""
    try:
        f, firma = _ricordo(d["pagina"], lang, compartimento)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".%d.tmp" % os.getpid())
        tmp.write_text(json.dumps({"firma": firma, "pagina": d}, ensure_ascii=False, default=str), "utf-8")
        os.replace(tmp, f)
    except OSError:
        pass


def ultima(pagina, lang, compartimento=""):
    """L'ultima pagina composta oggi, o None. Non apre il database."""
    try:
        f, firma = _ricordo(_pagina_valida(pagina), lang, compartimento)
        d = json.loads(f.read_text("utf-8"))
        fresca = datetime.fromtimestamp(f.stat().st_mtime).date() == datetime.now().date()
        return d["pagina"] if d.get("firma") == firma and fresca else None
    except (OSError, ValueError, KeyError):
        return None


def aperte(conn) -> int:
    """Quante decisioni aspettano una risposta (il numero accanto a Oggi)."""
    vietate = parole_escluse()
    return sum(1 for r in conn.execute(
        "SELECT titolo, testo, dati, cwd FROM voci WHERE tipo='decisioni' AND stato='aperta' "
        "AND pagina='oggi' AND (scade_at IS NULL OR scade_at>?)", (store.now(),))
        if not _vietata(vietate, *tuple(r)))


# --------------------------------------------------------------------------
# blocchi, esportare, importare
# --------------------------------------------------------------------------

def _blocchi_validi(blocchi) -> list:
    if not isinstance(blocchi, list) or not blocchi:
        raise BadInput("blocchi: una lista di tipi, nell'ordine in cui si vedono")
    fuori = []
    for b in blocchi:
        b = {"tipo": b} if isinstance(b, str) else b
        if not isinstance(b, dict) or b.get("tipo") not in TIPI:
            raise BadInput(f"blocco non valido: {b!r}. I tipi sono: {', '.join(TIPI)}")
        if b["tipo"] in [x["tipo"] for x in fuori]:
            raise BadInput(f"blocco ripetuto: {b['tipo']}")
        nuovo = {"tipo": b["tipo"]}
        if b.get("titolo"):
            nuovo["titolo"] = _campo("autore", b["titolo"])
        for k, massimo in (("giorni", 365), ("ore", 24 * 90)):
            if b.get(k) is not None:
                nuovo[k] = max(1, _numero(k, b[k], massimo))
        if b.get("per") == "progetto":
            nuovo["per"] = "progetto"
        fuori.append(nuovo)
    return fuori


def imposta(conn, pagina, blocchi=None, modello=None, titolo="", compartimento="") -> dict:
    """Cambia i blocchi di una pagina, o la riporta a un modello (`modello` senza
    `blocchi`: la riga salvata si toglie se il modello e' gia' quello di serie)."""
    chiave = _pagina_valida(pagina)
    if modello and modello not in MODELLI:
        raise BadInput(f"modello non valido: {modello}. Ci sono: {', '.join(MODELLI)}")
    pid = None
    if chiave.startswith("progetto:"):
        pid = _progetti(conn, chiave.split(":", 1)[1])[0]["id"]
    di_serie = ("progetto" if pid else "settimana" if chiave == "settimana" else "giornata")
    conn.execute("DELETE FROM pagine WHERE chiave=? AND compartimento=?", (chiave, compartimento))
    if blocchi is not None or titolo or (modello or di_serie) != di_serie:
        ts = store.now()
        conn.execute(
            "INSERT INTO pagine(chiave, titolo, modello, blocchi, project_id, compartimento, "
            "creata_at, aggiornata_at) VALUES(?,?,?,?,?,?,?,?)",
            (chiave, _campo("titolo", titolo), modello or di_serie,
             json.dumps(_blocchi_validi(blocchi) if blocchi is not None else [],
                        ensure_ascii=False), pid, compartimento, ts, ts))
    conn.commit()
    m, tit, bl, _ = _definizione(conn, chiave)
    return {"pagina": chiave, "modello": m, "titolo": tit, "blocchi": bl}


def esporta(conn, pagina="oggi", adesso=None) -> dict:
    """La pagina come file: i blocchi e le voci scritte. Restano fuori quello che viene dai
    dati, le sessioni, le cartelle e le immagini (sono file di questo computer)."""
    chiave = _pagina_valida(pagina)
    progetti = None
    if chiave.startswith("progetto:"):
        progetti = _progetti(conn, chiave.split(":", 1)[1])[1]
    modello, titolo, blocchi, _ = _definizione(conn, chiave)
    voci = []
    for tipo, mie in _scritte(conn, chiave, _adesso(adesso), progetti, parole_escluse()).items():
        for v in mie:
            dati = {k: x for k, x in v["dati"].items() if k not in ("immagine", "alt")}
            voci.append({"tipo": tipo, "chiave": v["chiave"], "titolo": v["titolo"],
                         "testo": v["testo"], "ordine": v["ordine"], "stato": v["stato"],
                         "nota": v["nota"], "autore": v["autore"], "scritta": v["creata_at"],
                         "risposta_il": v["risposta_at"],
                         "scade": v["scade_at"], **dati})
    return {"schema": SCHEMA, "pagina": chiave, "titolo": titolo, "modello": modello,
            "blocchi": blocchi, "voci": voci}


def _istante(ts):
    """Un istante ISO come lo scrive il database, o None se non si legge."""
    try:
        return _utc(datetime.fromisoformat(str(ts).replace("Z", "+00:00")))
    except ValueError:
        return None


def importa(conn, dati, pagina=None, **chi) -> dict:
    """Rimette una pagina esportata. Le voci con la stessa chiave si riscrivono, le altre
    restano. Una risposta gia' data entra com'e' e non parte per nessuno."""
    if not isinstance(dati, dict) or dati.get("schema") != SCHEMA:
        raise BadInput(f"non e' una pagina di Plancia: manca \"schema\": \"{SCHEMA}\"")
    chiave = _pagina_valida(pagina or dati.get("pagina"))
    if dati.get("blocchi"):
        voluti = _blocchi_validi(dati["blocchi"])
        if voluti != _definizione(conn, chiave)[2]:
            imposta(conn, chiave, voluti, dati.get("modello"), dati.get("titolo") or "",
                    chi.get("compartimento", ""))
    fatte = 0
    for v in dati.get("voci") or []:
        if not isinstance(v, dict):
            raise BadInput("voci: una lista di oggetti")
        v = dict(v)
        stato, nota = v.pop("stato", "aperta"), v.pop("nota", "")
        scritta, risposta_il = _istante(v.pop("scritta", None)), _istante(v.pop("risposta_il", None))
        if stato not in STATI:
            raise BadInput(f"stato non valido: {stato}")
        autore = v.pop("autore", "") or chi.get("autore", "")
        for k in ("sessione", "agente", "cwd", "rispondi_a"):
            v.pop(k, None)    # un file non dice a chi va una risposta: lo dice la voce che c'e' gia'
        sua = conn.execute(
            "SELECT sessione, agente, cwd, rispondi_a FROM voci WHERE pagina=? AND "
            "tipo='decisioni' AND tipo=? AND chiave=? AND compartimento=?",
            (chiave, v.get("tipo"), v.get("chiave"), chi.get("compartimento", ""))).fetchone()
        nuova = scrivi(conn, v.pop("tipo", None), pagina=chiave, autore=autore,
                       **dict({k: x for k, x in chi.items() if k != "autore"}, **dict(sua or {})), **v)
        if stato != nuova["stato"]:
            conn.execute("UPDATE voci SET stato=?, nota=?, risposta_at=? WHERE id=?",
                         (stato, nota, (risposta_il or store.now()) if stato in RISPOSTE else None,
                          nuova["id"]))
        if scritta:
            conn.execute("UPDATE voci SET creata_at=?, aggiornata_at=? WHERE id=?",
                         (scritta, scritta, nuova["id"]))
        conn.commit()
        fatte += 1
    return {"pagina": chiave, "voci": fatte}


def pulisci(conn, giorni=30) -> int:
    """Le voci scadute, tolte o risposte da un mese, e le immagini che non usa piu'
    nessuno. La chiama il giro freddo del sync."""
    prima = _utc(datetime.now().astimezone() - timedelta(days=giorni))
    n = conn.execute(
        "DELETE FROM voci WHERE (scade_at IS NOT NULL AND scade_at<?) OR "
        "(stato<>'aperta' AND COALESCE(risposta_at, aggiornata_at)<?)", (prima, prima)).rowcount
    conn.commit()
    usate = {store.jloads(r[0], {}).get("immagine") for r in conn.execute("SELECT dati FROM voci")}
    if cartella_immagini().is_dir():
        for f in cartella_immagini().iterdir():
            if f.name not in usate:
                f.unlink()
    return n
