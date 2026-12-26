"""Portare una risposta data sulla pagina alla conversazione che aveva chiesto.

Nessun modello di mezzo: recapitare non costa niente. Le strade, dalla piu' svelta:

- `posta`, se sul computer c'e' ormeggio (il plugin con le caselle fra sessioni): la
  risposta arriva fra una chiamata e l'altra e sveglia una sessione ferma. Si scrive
  alla casella che chi ha chiesto ha indicato, o all'id della sua sessione;
- gli hook di Plancia: la risposta si mette da parte in `~/.plancia/recapiti/<sessione>`
  e la consegnano `plancia-richiamo` (al prossimo messaggio in quella chat) e
  `plancia-hook` (quando la chat si riapre). Resta «in attesa» finche' l'hook non ha
  scritto davvero la sua uscita: se lo interrompono prima, la risposta torna in attesa;
- Codex non ha hook: legge le sue risposte con `plancia` azione=pagina op=risposte;
- se non si sa chi ha chiesto, la pagina offre la frase da copiare.

Non si usa il `SendMessage` di `riprendi.consegna_viva`: passa da un modello, e fra due
sessioni con permessi diversi il messaggio resta trattenuto e scade (misurato il
31/10/2026 e il 02/11/2026).

La risposta non parte subito: aspetta `FINESTRA` secondi, il tempo di ripensarci.
"""

import json
import os
import re
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

from . import config, piattaforma, store

#: secondi fra il tocco e la partenza: in questo tempo Annulla non lascia traccia
FINESTRA = 6

MITTENTE = "pagina-plancia"

_SESSIONE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_CASELLA = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@:+-]{0,80}$")

_FRASI = {
    "it": {
        "si": "sì", "no": "no", "cambia": "cambia",
        "testa": "Risposta dalla pagina di Plancia a «{titolo}»: {risposta}.",
        "domanda": "Avevi chiesto: {domanda}",
        "dopo": "Con un sì avevi detto: {dopo}",
        "nota": "Nota: {nota}",
        "coda": "È un tocco sulla pagina, non un messaggio in questa chat: se il passo "
                "pubblica, spende, cancella o scrive a qualcuno, chiedi conferma qui prima.",
        "ritiro": "Dalla pagina di Plancia: la risposta a «{titolo}» è stata annullata. "
                  "Se non hai ancora cominciato, fermati e aspetta quella nuova.",
    },
    "en": {
        "si": "yes", "no": "no", "cambia": "change it",
        "testa": "Answer from the Plancia page to “{titolo}”: {risposta}.",
        "domanda": "You had asked: {domanda}",
        "dopo": "With a yes you had said: {dopo}",
        "nota": "Note: {nota}",
        "coda": "This is a tap on the page, not a message in this chat: if the step "
                "publishes, spends, deletes or writes to someone, ask for confirmation here first.",
        "ritiro": "From the Plancia page: the answer to “{titolo}” was taken back. "
                  "If you have not started yet, stop and wait for the new one.",
    },
}


def _f(lang):
    return _FRASI["en" if lang == "en" else "it"]


def testo(voce: dict, lang="it", ritiro=False) -> str:
    """Quello che legge la sessione che aveva chiesto."""
    f, dati = _f(lang), voce.get("dati") or {}
    if ritiro:
        return f["ritiro"].format(titolo=voce["titolo"])
    righe = [f["testa"].format(titolo=voce["titolo"], risposta=f[voce["stato"]])]
    if dati.get("domanda"):
        righe.append(f["domanda"].format(domanda=dati["domanda"]))
    if voce["stato"] == "si":
        righe.append(f["dopo"].format(dopo=dati.get("se_si") or ""))
        if dati.get("frase"):
            righe.append(dati["frase"])
    if voce.get("nota"):
        righe.append(f["nota"].format(nota=voce["nota"]))
    righe.append(f["coda"])
    return "\n".join(righe)


# --------------------------------------------------------------------------
# dove va
# --------------------------------------------------------------------------

def posta_bin() -> str:
    """Il comando `posta` di ormeggio, o "". Non si cerca nel PATH: si usa quello che il
    plugin scrive nella cartella di Claude Code, o quello detto in config.json (`posta`)."""
    for c in (config.load_config().get("posta"),
              str(config.CLAUDE_DIR / "ormeggio" / "bin" / "posta")):
        if c and os.path.isfile(os.path.expanduser(c)) and os.access(os.path.expanduser(c), os.X_OK):
            return os.path.expanduser(c)
    return ""


def _nome_chat(conn, sessione: str) -> str:
    r = conn.execute("SELECT title FROM sessions WHERE session_id=?", (sessione,)).fetchone()
    return (r["title"] or "") if r else ""


def destino(conn, voce: dict) -> dict:
    """Che cosa succede se si risponde a questa voce, da dire PRIMA del tocco.

    `come`: "subito" (chat aperta, arriva da se'), "prossimo" (chat aperta, la legge al
    prossimo messaggio), "riapre" (chat chiusa, la trova quando si riapre), "casella"
    (una casella di posta), "codex" (la legge da Plancia) o "copia" (non si sa a chi)."""
    from . import riprendi
    a, sessione = voce.get("rispondi_a") or "", voce.get("sessione") or ""
    posta = bool(posta_bin())
    if a and not _SESSIONE.match(a):
        if posta and _CASELLA.match(a):
            return {"come": "casella", "chat": a, "sessione": ""}
        a = ""
    sessione = a or sessione
    if not sessione:
        return {"come": "copia", "chat": "", "sessione": ""}
    fuori = {"chat": _nome_chat(conn, sessione), "sessione": sessione}
    if (voce.get("agente") or "claude") == "codex" and not a:
        return dict(fuori, come="codex")
    aperta = any(sid == sessione and riprendi._pid_vivo(pid)
                 for pid, sid in riprendi._registro_sessioni_claude())
    return dict(fuori, come=("subito" if posta else "prossimo") if aperta else "riapre")


# --------------------------------------------------------------------------
# le risposte messe da parte per gli hook
# --------------------------------------------------------------------------

def _file(sessione: str):
    return config.DATA_DIR / "recapiti" / f"{sessione}.jsonl"


def _accoda(sessione: str, righe: list) -> None:
    if righe:
        f = _file(sessione)
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in righe))


def _quale(voce: dict) -> str:
    """Il nome di UNA risposta: il numero della domanda e quando si e' risposto. Con quello
    si toglie lei sola, e si sa che e' lei a essere stata letta."""
    return f"{voce['id']}@{voce['risposta_at']}"


def metti_da_parte(sessione: str, messaggio: str, quale: str = "") -> None:
    """`quale` e' il nome della risposta (`_quale`); un ritiro non ne ha."""
    _accoda(sessione, [{"ts": store.now(), "quale": quale, "testo": messaggio}])


def _leggi(f) -> list:
    righe = []
    for riga in f.read_text("utf-8").splitlines():
        try:
            r = json.loads(riga)
            righe.append({"ts": r.get("ts"), "quale": r.get("quale") or "", "testo": r["testo"]})
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return righe


#: dopo tanti secondi una risposta presa e mai confermata torna in attesa: l'hook che
#: l'aveva presa e' stato interrotto (ha tre secondi)
PRESA_MAX = 60

_prese = []   # i file presi da questo processo e non ancora confermati


def _prendi(sessione: str):
    """Prende il file di una sessione spostandolo, cosi' due processi insieme non lo leggono
    due volte. Torna il percorso nuovo, o None. L'ora della presa sta nel nome."""
    if not sessione or not _SESSIONE.match(sessione):
        return None
    preso = _file(sessione).with_name(
        f"{sessione}.{int(time.time())}.{uuid.uuid4().hex[:8]}.preso")
    try:
        os.replace(_file(sessione), preso)
    except OSError:
        return None
    return preso


def prendi(sessione: str) -> str:
    """Le risposte che aspettano questa sessione, per un hook. Chi le ha scritte davvero
    nell'uscita chiama `conferma()`; se non ci arriva, `raccogli` le rimette in attesa."""
    preso = _prendi(sessione)
    if not preso:
        return ""
    _prese.append(preso)
    return "\n\n".join(r["testo"] for r in _leggi(preso))


def conferma() -> None:
    """Quello che questo processo ha preso e' arrivato. L'hook non apre l'archivio: lascia
    il segno (`.letto`) e il server segna le voci (`raccogli`)."""
    while _prese:
        preso = _prese.pop()
        try:
            os.replace(preso, preso.with_suffix(".letto"))
        except OSError:
            pass


def ritira(sessione: str) -> str:
    """Prende e conferma insieme."""
    testo = prendi(sessione)
    conferma()
    return testo


def togli(sessione: str, voce: dict) -> bool:
    """Toglie da dove aspetta la risposta a una domanda sola: le altre per la stessa
    sessione restano. False se non c'e' piu' (l'ha presa un hook)."""
    preso = _prendi(sessione)
    if not preso:
        return False
    righe = _leggi(preso)
    altre = [r for r in righe if r["quale"] != _quale(voce)]
    _accoda(sessione, altre)
    preso.unlink()
    return len(altre) < len(righe)


def raccogli(conn) -> int:
    """Segna consegnate le voci che gli hook hanno confermato, e rimette in attesa quelle
    prese da un hook che poi non ha finito. Torna quante ne ha segnate."""
    cartella, segnate = config.DATA_DIR / "recapiti", 0
    if not cartella.is_dir():
        return 0
    for f in sorted(cartella.glob("*.letto")):
        try:
            for quale in {r["quale"] for r in _leggi(f)} - {""}:
                vid, _, quando = quale.partition("@")
                segnate += conn.execute(
                    "UPDATE voci SET recapito='consegnata', recapito_at=? "
                    "WHERE id=? AND risposta_at=? AND recapito='in attesa'",
                    (store.now(), vid, quando)).rowcount
            conn.commit()
            f.unlink()
        except OSError:
            continue
    for f in sorted(cartella.glob("*.preso")):
        sessione, presa = f.name.split(".")[:2]
        if not presa.isdigit() or time.time() - int(presa) < PRESA_MAX:
            continue
        # due giri insieme: la rimette uno solo
        mia = f.with_name(f"{sessione}.{int(time.time())}.{uuid.uuid4().hex[:8]}.preso")
        try:
            os.replace(f, mia)
            _accoda(sessione, _leggi(mia))
            mia.unlink()
        except OSError:
            continue
    return segnate


# --------------------------------------------------------------------------
# la partenza
# --------------------------------------------------------------------------

def _manda_posta(a: str, messaggio: str) -> tuple:
    try:
        r = subprocess.run([posta_bin(), "scrivi", a, MITTENTE], input=messaggio,
                           capture_output=True, text=True, timeout=20,
                           **piattaforma.opzioni_figlio(), **piattaforma.opzioni_utf8())
    except (OSError, subprocess.SubprocessError) as exc:
        return False, type(exc).__name__
    if r.returncode != 0:
        return False, (r.stderr or r.stdout or "").strip()[:200]
    return True, ""


def manda(conn, voce: dict, messaggio: str, ritiro=False) -> tuple:
    """Manda `messaggio` a chi ha scritto la voce. Torna `(recapito, nota)`:
    "consegnata" (e' nella sua posta), "in attesa" (la prende l'hook, o Codex),
    "da copiare" (non si sa a chi)."""
    d = destino(conn, voce)
    if d["come"] == "copia":
        return "da copiare", ""
    if d["come"] == "codex":
        return "in attesa", ""
    if posta_bin():
        ok, perche = _manda_posta(d["sessione"] or d["chat"], messaggio)
        if ok:
            return "consegnata", ""
        if not d["sessione"]:
            return "da copiare", perche
    metti_da_parte(d["sessione"], messaggio, "" if ritiro else _quale(voce))
    return "in attesa", ""


def richiama(conn, voce: dict, recapito: str, lang="it") -> None:
    """Riprende una risposta gia' partita: se la chat non l'ha ancora letta basta toglierla
    da dove aspetta, altrimenti le si manda il ritiro."""
    if recapito == "in attesa" and togli(destino(conn, voce)["sessione"], voce):
        return
    if recapito in ("consegnata", "in attesa"):
        manda(conn, voce, testo(voce, lang, ritiro=True), ritiro=True)


def fra(secondi: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=secondi)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parti(conn, adesso=None, solo=None) -> list:
    """Fa partire le risposte la cui finestra per ripensarci e' finita. Le prende una
    alla volta con un UPDATE condizionato: due processi insieme (il server e il comando
    da terminale) non ne mandano due copie. Torna gli id partiti."""
    from . import pagina, recap
    adesso = adesso or store.now()
    lang, partite = recap.lang_or_default(), []
    dove, valori = " AND id=?" if solo else "", ([solo] if solo else [])
    for r in conn.execute("SELECT id FROM voci WHERE recapito='in partenza' AND "
                          f"(recapito_at IS NULL OR recapito_at <= ?){dove}",
                          [adesso] + valori).fetchall():
        presa = conn.execute("UPDATE voci SET recapito='parte' WHERE id=? AND "
                             "recapito='in partenza'", (r["id"],)).rowcount
        conn.commit()
        if not presa:
            continue
        voce = pagina.voce(conn, r["id"])
        if voce["stato"] not in pagina.RISPOSTE:
            continue    # nel frattempo la domanda e' stata annullata o riscritta
        esito, nota = manda(conn, voce, testo(voce, lang))
        ancora = conn.execute(
            "UPDATE voci SET recapito=?, recapito_nota=?, recapito_at=? "
            "WHERE id=? AND recapito='parte'", (esito, nota, store.now(), r["id"])).rowcount
        conn.commit()
        if not ancora:
            # annullata (o riscritta) mentre partiva: la chat l'ha avuta, e va avvisata
            richiama(conn, voce, esito, lang)
        partite.append(r["id"])
    return partite
