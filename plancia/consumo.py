"""Quanti token si consumano, giorno per giorno, letti dalle trascrizioni.

Non chiama nessun modello e non stima niente: somma l'`usage` che Claude Code scrive
accanto a ogni risposta. Una risposta occupa piu' righe della trascrizione (una per
pezzo: testo, strumento, ragionamento) e ogni riga ripete lo stesso `usage` con lo
stesso id di messaggio: sommarle tutte conta la stessa risposta piu' volte (misurato il
26/12/2026 su dodici trascrizioni vere: 3,3 volte). Qui ogni messaggio conta una volta.

I giorni sono quelli del calendario di chi usa il computer, non quelli UTC.
"""

import os
import re
from datetime import datetime, timedelta, timezone

from . import store

#: quanti giorni si recuperano la prima volta, dalle trascrizioni gia' lette
GIORNI_RECUPERO = 7

_ID = re.compile(rb'"id":"(msg_[^"]+)"')
_OUT = re.compile(rb'"output_tokens":(\d+)')
_IN = re.compile(rb'"(?:input_tokens|cache_read_input_tokens|cache_creation_input_tokens)":(\d+)')
_TS = re.compile(rb'"timestamp":"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)')


def giorno_locale(ts: str) -> str:
    """Il giorno (YYYY-MM-DD) in ora locale di un istante UTC, "" se non si legge."""
    try:
        quando = datetime.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return ""
    return quando.replace(tzinfo=timezone.utc).astimezone().strftime("%Y-%m-%d")


def _somma(giorni: dict, giorno: str, fuori: int, dentro: int) -> None:
    v = giorni.setdefault(giorno, [0, 0])
    v[0] += fuori
    v[1] += dentro


def segna(acc: dict, ts, msg_id, usage: dict) -> None:
    """Somma l'`usage` di una riga della trascrizione al suo giorno, se il messaggio
    non e' quello della riga prima. `acc` e' l'accumulatore di `ingest.scan_session_file`."""
    if msg_id and msg_id == acc["ultimo_msg"]:
        return
    acc["ultimo_msg"] = msg_id
    giorno = giorno_locale(ts or "")
    if giorno:
        _somma(acc["giorni"], giorno, usage.get("output_tokens") or 0,
               (usage.get("input_tokens") or 0) + (usage.get("cache_read_input_tokens") or 0)
               + (usage.get("cache_creation_input_tokens") or 0))


def salva(conn, session_id: str, giorni: dict, da_capo=False) -> None:
    """Aggiunge i token di una sessione ai suoi giorni; `da_capo` li sostituisce (la
    trascrizione e' stata riletta dall'inizio)."""
    if da_capo:
        conn.execute("DELETE FROM consumo WHERE session_id=?", (session_id,))
    for giorno, (fuori, dentro) in giorni.items():
        conn.execute(
            "INSERT INTO consumo(giorno, session_id, token_out, token_in) VALUES(?,?,?,?) "
            "ON CONFLICT(giorno, session_id) DO UPDATE SET "
            "token_out=token_out+excluded.token_out, token_in=token_in+excluded.token_in",
            (giorno, session_id, fuori, dentro))


def _leggi_vecchia(percorso, fino_a: int, dal: str) -> dict:
    """I token per giorno di una trascrizione gia' letta, dal giorno `dal` in poi. Cerca
    i campi nei byte senza aprire il JSON: qui servono quattro numeri, non il testo."""
    giorni, ultimo, letti = {}, None, 0
    with open(percorso, "rb") as fh:
        for riga in fh:
            letti += len(riga)
            if letti > fino_a:
                break
            if b'"type":"assistant"' not in riga:
                continue
            ts, m = _TS.search(riga), _ID.search(riga)
            if not ts or not m or m.group(1) == ultimo:
                continue
            ultimo = m.group(1)
            giorno = giorno_locale(ts.group(1).decode())
            out = _OUT.search(riga)
            if giorno >= dal and out:
                _somma(giorni, giorno, int(out.group(1)),
                       sum(int(x) for x in _IN.findall(riga)[:3]))
    return giorni


def recupera(conn, progress=None) -> int:
    """La prima volta, i giorni recenti delle sessioni che il sync aveva gia' letto prima
    che questa tabella esistesse. Una volta sola: poi ci pensa il sync, riga per riga."""
    if store.get_meta(conn, "consumo_da"):
        return 0
    dal = (datetime.now() - timedelta(days=GIORNI_RECUPERO)).strftime("%Y-%m-%d")
    fatte = 0
    for r in conn.execute(
            "SELECT session_id, file, bytes_scanned FROM sessions WHERE ended_at >= ? "
            "AND COALESCE(agent,'claude')='claude' AND file IS NOT NULL", (dal,)).fetchall():
        if not os.path.isfile(r["file"]):
            continue
        try:
            giorni = _leggi_vecchia(r["file"], r["bytes_scanned"] or 0, dal)
        except OSError:
            continue
        salva(conn, r["session_id"], giorni, da_capo=True)
        conn.commit()
        fatte += 1
        if progress:
            progress(f"consumi: {fatte} sessioni")
    store.set_meta(conn, "consumo_da", dal)
    conn.commit()
    return fatte


def settimana(conn, adesso=None, progetti=None, giorni=7) -> dict:
    """I token scritti dai modelli negli ultimi `giorni`, per giorno e per chat.

    Torna `{"dal", "totale", "oggi", "giorni": [{"giorno", "token"}], "chat": [{"titolo",
    "token", "progetto", ...}]}`: i giorni ci sono tutti, anche quelli a zero, e le chat
    dalla piu' cara. Per chat e non per progetto: chi apre le sessioni in un contenitore
    (`~/dev`) avrebbe una riga sola con dentro tutto."""
    adesso = adesso or datetime.now()
    elenco = [(adesso - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(giorni - 1, -1, -1)]
    dove, valori = "", [elenco[0]]
    if progetti:
        dove = " AND s.project_id IN (%s)" % ",".join("?" * len(progetti))
        valori += list(progetti)
    base = ("FROM consumo c JOIN sessions s ON s.session_id=c.session_id "
            "LEFT JOIN projects p ON p.id=s.project_id "
            f"WHERE c.giorno >= ? AND {store.visibile()}{dove}")
    per_giorno = {r[0]: r[1] for r in conn.execute(
        f"SELECT c.giorno, SUM(c.token_out) {base} GROUP BY c.giorno", valori)}
    chat = [dict(r) for r in conn.execute(
        "SELECT s.session_id AS sessione, COALESCE(s.title,'') AS titolo, s.cwd, "
        "p.key AS progetto, p.name AS progetto_nome, SUM(c.token_out) AS token "
        f"{base} GROUP BY s.session_id HAVING token > 0 ORDER BY token DESC LIMIT 40", valori)]
    return {"dal": elenco[0], "totale": sum(per_giorno.values()),
            "oggi": per_giorno.get(elenco[-1], 0),
            "giorni": [{"giorno": g, "token": per_giorno.get(g, 0)} for g in elenco],
            "chat": chat}
