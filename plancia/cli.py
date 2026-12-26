"""Riga di comando di Plancia."""

import argparse
import functools
import json
import os
import sys
import webbrowser
from datetime import datetime, timedelta, timezone

from . import __version__, actions, briefing, config, store


# --------------------------------------------------------------------------
# Compartimenti (plancia/compartimenti_viste.py): il comando `plancia` da
# terminale e' un lettore dell'archivio come l'MCP, e una sessione di un
# compartimento nominato lo lancia dalla sua shell (la skill installata glielo
# insegna). Capisce di che compartimento e' chi lo lancia con le stesse regole
# dell'MCP: `CLAUDE_CODE_SESSION_ID` e la cartella corrente dell'ambiente (piu'
# la cartella in cui la sessione e' stata aperta, se il suo transcript si
# trova). Un terminale umano, senza id di sessione e con la cartella fuori da
# ogni nominato, e' il predefinito e vede il predefinito; dentro la cartella di
# un nominato vede quel nominato. Senza compartimenti in config non cambia niente.
# --------------------------------------------------------------------------

def _vista():
    """La `Vista` di chi lancia il comando: `lettura` (con le viste) per
    leggere, `conn` per scrivere dopo i controlli. Una sessione con segnali di
    piu' compartimenti non vede niente e il comando esce."""
    from . import compartimenti_viste as viste
    v = viste.apri_vista()
    if v.incerta:
        v.chiudi()
        sys.exit(viste.MSG_INCERTO)
    return v


def _solo_fuori_dai_nominati(v):
    """I comandi che amministrano tutta Plancia (riordino dei padri, semina,
    attribuzioni in blocco) non si lanciano dalla sessione di un compartimento
    nominato."""
    from . import compartimenti_viste as viste
    if v.nominato:
        v.chiudi()
        sys.exit(viste.MSG_AMMINISTRAZIONE)


def _con_rifiuti(f):
    """Un comando che scrive: il rifiuto di toccare un oggetto di un altro
    compartimento (`actions.BadInput`) e' un messaggio e un'uscita 1, non un
    traceback."""
    @functools.wraps(f)
    def chiama(args):
        try:
            return f(args)
        except actions.BadInput as exc:
            print(str(exc), file=sys.stderr)
            return 1
    return chiama


#: Quanto si aspetta la risposta di `/api/status` prima di dire che nessuno
#: risponde: un server di Plancia sotto carico puo' metterci qualche secondo.
_ATTESA_STATO = 8


def _chi_ascolta(port):
    """Chi risponde su 127.0.0.1:`port`: "plancia" se e' un server di Plancia (lo
    dice l'intestazione `Server`), "altro" se risponde qualcos'altro, "muto" se la
    porta e' aperta ma nessuno risponde in tempo (un Plancia sotto carico, per
    esempio: il timeout e' largo apposta), None se la porta e' libera."""
    import socket
    import urllib.error
    import urllib.request
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            pass
    except OSError:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status",
                                    timeout=_ATTESA_STATO) as res:
            intestazioni = res.headers
    except urllib.error.HTTPError as exc:
        intestazioni = exc.headers
    except Exception as exc:
        motivo = getattr(exc, "reason", exc)
        if isinstance(exc, (socket.timeout, TimeoutError)) or isinstance(
                motivo, (socket.timeout, TimeoutError)):
            return "muto"
        return "altro"
    return "plancia" if (intestazioni.get("Server") or "").startswith("Plancia") else "altro"


def _porta_occupata(port, chi="altro") -> int:
    if chi == "muto":
        print(f"la porta {port} e' occupata, forse da Plancia che non risponde: "
              "riprova fra un momento, oppure scegli un'altra porta con "
              "`plancia serve --port N`.", file=sys.stderr)
        return 1
    print(f"la porta {port} e' occupata da un altro programma (non e' Plancia): "
          "scegli un'altra porta con `plancia serve --port N`.", file=sys.stderr)
    return 1


def _gia_in_ascolto(port, apri) -> int:
    url = f"http://127.0.0.1:{port}"
    print(f"Plancia e' gia' in ascolto su {url}")
    if apri:
        webbrowser.open(url)
    return 0


def cmd_serve(args):
    """Avvia la dashboard. Se un server di Plancia gira gia' sulla porta (quello
    dell'avvio automatico) lo dice, e con `--open` apre il browser su quello,
    invece di cadere con un traceback sulla porta occupata."""
    from . import api
    port = int(args.port or config.load_config().get("port", config.DEFAULT_PORT))
    chi = _chi_ascolta(port)
    if chi == "plancia":
        return _gia_in_ascolto(port, args.open)
    if chi in ("altro", "muto"):
        return _porta_occupata(port, chi)
    try:
        api.serve(port=args.port, open_browser=args.open, sync_first=not args.no_sync)
    except OSError as exc:
        # la porta si e' occupata fra il controllo e l'avvio (EADDRINUSE: 98 su
        # Linux, 48 su macOS, WinError 10048 su Windows)
        import errno
        if exc.errno in (errno.EADDRINUSE, 10048) or getattr(exc, "winerror", None) == 10048:
            chi = _chi_ascolta(port)
            if chi == "plancia":
                return _gia_in_ascolto(port, args.open)
            return _porta_occupata(port, chi if chi == "muto" else "altro")
        raise


def cmd_sync(args):
    from . import ingest
    last = [""]

    def progress(msg):
        if msg != last[0]:
            last[0] = msg
            sys.stderr.write(f"\r\x1b[K{msg}")
            sys.stderr.flush()

    res = ingest.sync(full=args.full, progress=progress, skip_git=args.skip_git,
                      modo=args.modo, ricalcola=args.riattribuisci)
    sys.stderr.write("\r\x1b[K")
    for key, value in res.items():
        print(f"{key}: {value}")


def cmd_mcp(args):
    from . import mcp
    return mcp.main()


@_con_rifiuti
def cmd_briefing(args):
    from . import compartimenti_viste as viste
    if viste.attivo() is None:
        print(briefing.build(project=args.project) if args.project
              else briefing.write_cache())
        return
    # con i compartimenti: il briefing di chi lancia (i file per compartimento si
    # riscrivono lo stesso: e' anche il comando che li rinfresca)
    v = _vista()
    try:
        if not args.project:
            briefing.write_cache()
        print(briefing.build(v.lettura, project=args.project, esteso=bool(args.project)))
    finally:
        v.chiudi()


def cmd_recap(args):
    from . import recap, voice
    v = _vista()
    try:
        # quello della mattina parte da un orario, gli altri li chiede una persona
        data = recap.build(v.lettura, args.day, args.lang, args.engine, mano=not args.daily)
    finally:
        v.chiudi()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return
    print(data["testo"])
    if args.notify:
        cmd_notifica("Plancia", data["testo"])
    if args.speak or (args.daily and config.load_config().get("riepilogo_voce")):
        info = voice.parla(data["testo"], data["lingua"], args.voce, attendi=not args.background)
        if info["motore"] == "nessuno":
            print("\n[voce non disponibile: %s]" % _perche_senza_voce(info), file=sys.stderr)
        else:
            print(f"\n[voce: {info['motore']} · {info['file']}]", file=sys.stderr)


def _perche_senza_voce(info) -> str:
    """Perché `voice.parla` non ha detto niente (motore "nessuno"): la frase con
    cosa installare, non un "[nessuno] None"."""
    return info.get("errore") or "nessun motore vocale su questa macchina"


def _avvisa_se_muto(info):
    """La risposta e' gia' stampata: se la voce non ha detto niente (nessun motore,
    o un motore che non ha funzionato) lo si dice su stderr, non si tace."""
    if info and info.get("motore") == "nessuno":
        print("\n[voce non disponibile: %s]" % _perche_senza_voce(info), file=sys.stderr)


def cmd_notifica(titolo, testo):
    """Una notifica di sistema. Su macOS la pubblica Plancia.app (col suo nome e un
    pulsante per aprirla); se l'app non c'e', osascript (`piattaforma.comando_notifica`).
    Dove non si sa farne una, e' silenziosa: niente notifica e' meglio di un errore."""
    import subprocess
    from . import piattaforma
    if piattaforma._p(None) == piattaforma.MAC and _notifica_con_app(titolo, testo):
        return
    argv = piattaforma.comando_notifica(titolo, testo[:220])
    if not argv:
        return
    try:
        piattaforma.esegui(argv, capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    except Exception:
        pass


def _notifica_con_app(titolo, testo) -> bool:
    """Lascia titolo e testo in `<dati>/notifiche/<id>.json` e chiede a Plancia.app di
    pubblicarli. False se l'app non risponde all'indirizzo plancia:// (non installata):
    il file si toglie e si ripiega su osascript."""
    import subprocess
    import uuid
    from . import piattaforma
    cartella = config.DATA_DIR / "notifiche"
    ident = uuid.uuid4().hex
    percorso = cartella / f"{ident}.json"
    try:
        cartella.mkdir(parents=True, exist_ok=True)
        percorso.write_text(json.dumps({"titolo": titolo, "testo": testo[:1000]},
                                       ensure_ascii=False), "utf-8")
        r = piattaforma.esegui(piattaforma.comando_notifica_app(ident), capture_output=True,
                               timeout=20, stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            return True
    except Exception:
        pass
    try:
        percorso.unlink()
    except OSError:
        pass
    return False


def cmd_ask(args):
    from . import recap, voice
    domanda = " ".join(args.domanda)
    from . import compartimenti_viste as viste
    v = _vista()
    try:
        schede = None
        if v.attiva:
            schede = lambda q: viste.cerca_schede(v.lettura, v.ombra, q, 8)  # noqa: E731
        risposta = recap.answer(domanda, args.lang, v.lettura, schede=schede)
    finally:
        v.chiudi()
    print(risposta)
    if args.speak:
        info = voice.parla(risposta, recap.lang_or_default(args.lang), args.voce,
                           attendi=not args.background)
        _avvisa_se_muto(info)


def _stampa_scheda(proposta):
    """La scheda di una proposta di Jarvis, riga per riga, come la vede il pannello."""
    print(f"  {proposta['titolo']}")
    for r in proposta.get("righe") or []:
        print(f"    {r['k']}: {r['v']}")
    if proposta.get("avviso"):
        print(f"  {proposta['avviso']}")


def _conferma_a_tastiera(lang) -> bool:
    """Chiede a chi e' davanti al terminale. Senza un terminale vero (un agente che
    lancia il comando, una pipe, uno script) non si chiede e non si conferma: la
    conferma e' di una persona, e una risposta preparata nello stdin non lo e'."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    domanda = {"it": "Confermi? [s/N] ", "es": "Confirmas? [s/N] "}.get(lang, "Confirm? [y/N] ")
    try:
        risposta = input(domanda).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return risposta in ("s", "si", "sì", "y", "yes")


def cmd_jarvis(args):
    from . import jarvis, recap, voice
    frase = " ".join(args.frase)
    lang = recap.lang_or_default(args.lang)
    if not jarvis.acceso():
        print(jarvis.spento(lang), file=sys.stderr)
        return 1
    v = _vista()
    try:
        esito = jarvis.esegui(frase, lang, vista=v)
        print(f"[{esito['tipo']}] {esito['risposta']}")
        if esito.get("azione"):
            print(f"  azione: {esito['azione']}")
        proposta = esito.get("proposta")
        if proposta:
            # Niente parte da una frase: la scheda si mostra, e parte solo se la
            # persona davanti al terminale risponde di si'.
            _stampa_scheda(proposta)
            if _conferma_a_tastiera(lang):
                fatto = jarvis.conferma(proposta["id"], lang, vista=v)
                print(f"[{fatto['tipo']}] {fatto['risposta']}")
                if fatto.get("azione"):
                    print(f"  azione: {fatto['azione']}")
                esito = fatto
            else:
                jarvis.rifiuta(proposta["id"], (v.visore or "") if v else "")
                print("  non eseguito: serve la conferma di una persona a un terminale "
                      "interattivo (o il pulsante Conferma della dashboard).")
    finally:
        v.chiudi()
    if args.speak and not esito.get("muto"):
        info = voice.parla(esito["risposta"], esito.get("lingua", "it"), attendi=True)
        _avvisa_se_muto(info)


def cmd_say(args):
    from . import recap, voice
    testo = " ".join(args.testo)
    info = voice.parla(testo, recap.lang_or_default(args.lang), args.voce, attendi=True)
    if info["motore"] == "nessuno":
        print("non ho detto niente: %s" % _perche_senza_voce(info), file=sys.stderr)
        return 1
    print(f"[{info['motore']}]" + (f" {info['file']}" if info.get("file") else ""))


def cmd_voice(args):
    from . import voice
    if args.azione == "stato":
        print(json.dumps(voice.stato(), ensure_ascii=False, indent=2))
    elif args.azione == "voci":
        for nome, loc in voice.voci_sistema():
            print(f"{loc}  {nome}")
    elif args.azione == "prova":
        from . import recap
        lang = recap.lang_or_default(args.lang)
        frase = {"it": "Plancia è pronta. Ti leggo il riepilogo quando vuoi.",
                 "en": "Plancia is ready. I can read you the recap whenever you want.",
                 "es": "Plancia está lista. Te leo el resumen cuando quieras."}.get(
                     lang, "Plancia is ready.")
        info = voice.parla(frase, lang, args.voce, attendi=True)
        if info["motore"] == "nessuno":
            print("prova non riuscita, nessuna voce: %s" % _perche_senza_voce(info),
                  file=sys.stderr)
            return 1
        print(f"[{info['motore']} · {voice.voce_per(lang) or 'voce predefinita'}] ok")


def cmd_voce(args):
    """`plancia voce installa` e `plancia voce prova`: Kokoro, la voce neurale di Jarvis."""
    from . import kokoro, recap, voice
    if args.azione == "installa":
        return kokoro.installa(si=args.si, python=args.python)
    lang = recap.lang_or_default(args.lang)
    spiegato = voice.spiega_neurale(lang)
    nomi = {"kokoro": "Kokoro", "pocket": "Pocket", "voicebox": "Voicebox"}
    if spiegato["scelto"]:
        extra = f" (voce {spiegato['voce']}, lingua {lang})" if spiegato["scelto"] == "kokoro" else ""
        print(f"La voce neurale sarebbe: {nomi[spiegato['scelto']]}{extra}.")
    else:
        print("Nessuna voce neurale locale adesso.")
    for n, r in enumerate(spiegato["righe"], 1):
        print(f"  {n}. {nomi[r['motore']]:<9} {r['esito']:<24} {r['perche']}")
    print(f"  {len(spiegato['righe']) + 1}. Voci di sistema: {spiegato['sistema']}")
    if args.carica:
        if spiegato["scelto"] != "kokoro":
            print("--carica: Kokoro non e' il motore scelto, non lo carico.")
            return 1
        return _carica_kokoro(kokoro, voice, lang)
    return 0 if spiegato["scelto"] else 1


def _carica_kokoro(kokoro, voice, lang):
    """`voce prova --carica`: avvia il lavoratore e sintetizza una frase in un file. Non
    suona niente; alla fine chiude il lavoratore."""
    import time
    frase = {"it": "Plancia è pronta. Ti leggo il riepilogo quando vuoi.",
             "en": "Plancia is ready. I can read you the recap whenever you want.",
             "es": "Plancia está lista. Te leo el resumen cuando quieras."}.get(lang, "Plancia is ready.")
    voice.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    out = voice.AUDIO_DIR / "prova-kokoro.wav"
    try:
        inizio = time.perf_counter()
        info = kokoro.sintetizza(frase, lang, out, attesa=120)
        totale = time.perf_counter() - inizio
        st = kokoro.stato()["lavoratore"]
        rtf = (info["ms"] / 1000.0 / info["durata"]) if info.get("durata") else 0
        print(f"Kokoro ha sintetizzato {info['durata']} s di audio in {info['ms']} ms "
              f"(fattore {rtf:.2f}); dal lancio al file {totale:.1f} s, modello caricato in "
              f"{st.get('caricato_ms')} ms, picco di memoria {st.get('picco_mb')} MB. "
              f"File (non suonato): {info['file']}")
        return 0
    except kokoro.ErroreKokoro as exc:
        print(f"Kokoro non ha risposto: {exc}", file=sys.stderr)
        return 1
    finally:
        kokoro.spegni()


@_con_rifiuti
def cmd_task(args):
    v = _vista()
    conn = v.conn
    try:
        if args.azione == "add":
            # un task nato da un nominato e' del nominato; da un altro
            # compartimento non si scrive su un progetto che non e' suo
            task = actions.task_add(conn, " ".join(args.testo),
                                    project=v.progetto(args.project),
                                    priority=args.priority, due=args.due,
                                    compartimento=v.tag)
            print(f"#{task['id']} {task['title']}")
        elif args.azione == "done":
            tid = int(args.testo[0])
            v.oggetto(actions.task_get, tid, "il task")
            task = actions.task_update(conn, tid, status="fatto")
            print(f"chiuso #{task['id']} {task['title']}")
        else:
            rows = actions.tasks_list(v.lettura, args.status, args.project, 100)
            if not rows:
                print("nessun task")
            for t in rows:
                mark = {"fatto": "×", "in corso": "»", "bloccato": "!"}.get(t["status"], "·")
                proj = f"  [{t['project']}]" if t["project"] else ""
                due = f"  scade {t['due']}" if t["due"] else ""
                print(f"{mark} #{t['id']:<4} {t['title']}{proj}{due}")
    finally:
        v.chiudi()


def cmd_lavagna(args):
    from . import lavagna
    vis = _vista()
    conn = vis.lettura
    try:
        c = lavagna.conteggi(conn)
        print("  " + "   ".join(f"{f}: {d.get('aperti', 0)} aperti" for f, d in c.items()))
        print()
        for v in lavagna.elenco(conn, args.stato, args.fonte, 100):
            prog = f"  [{v['progetto']}]" if v["progetto"] else ""
            print(f"{v['fonte']:<8} {v['stato']:<9} {v['titolo'][:64]}{prog}")
    finally:
        vis.chiudi()


@_con_rifiuti
def cmd_manda(args):
    from . import cantiere, riprendi
    # LOTTO-L3-RIPRENDI-UI punto 3: "manda" resta un alias di "riprendi
    # --background" per un rilascio, non sparisce di colpo sotto chi lo ha
    # già in uno script. L'avviso va su stderr, cosi' uno script che legge
    # solo stdout (es. `plancia manda ... | qualcosa`) non lo vede mescolato
    # all'output vero.
    print("«plancia manda» e' un alias di «plancia riprendi --background»: "
          "sparira' in un prossimo rilascio.", file=sys.stderr)
    v = _vista()
    conn = v.conn
    try:
        progetto = v.progetto(args.progetto, chiave=True)
        if v.nominato and progetto is None:
            # senza un progetto l'agente partirebbe in una cartella qualunque,
            # che non e' detto sia del compartimento
            raise actions.BadInput("da un compartimento nominato serve un progetto "
                                   "del compartimento (--progetto).")
        if args.task:
            v.oggetto(actions.task_get, args.task, "il task")
        # Stessa porta di "riprendi --background" (riprendi.lancia): con un
        # task, il lavoro riprende la SUA sessione (chiusa: stesso id; viva:
        # non parte niente; persa: nuova, detto qui sotto). Senza questo,
        # "manda" e "riprendi --background" sullo stesso task avrebbero
        # comportamenti diversi, e non sarebbe piu' un vero alias.
        # Il lancio vive in un thread di QUESTO processo (vedi il docstring di
        # cantiere.py): se il comando esce senza aspettarlo, il thread muore, il
        # lancio resta "in coda" per sempre e il task resta "in corso" senza che
        # niente lavori. Quindi qui si aspetta sempre, con o senza --attendi (che
        # resta accettato, e non fa piu' differenza): come `riprendi --background`.
        print("Il lavoro gira dentro questo comando: resto in attesa che finisca.",
              file=sys.stderr)
        r = riprendi.lancia(conn, " ".join(args.titolo), progetto=progetto,
                            istruzioni=args.istruzioni or "", agente=args.agente,
                            modo=args.modo, task_id=args.task, attendi=True,
                            compartimento=v.tag, lett=v.lettura)
        if not r.get("lanciato"):
            return _stampa_non_lanciato(r)
        print(f"lancio #{r['run']} · {r['agente']} · {r['modo']} · {r['cwd']}")
        if args.task:
            print("  " + r["piano"]["avviso"])
        d = cantiere.dettaglio(conn, r["run"])
        print(f"\n[{d['stato']}] {(d['esito'] or '')[:600]}")
    finally:
        v.chiudi()


def _stampa_non_lanciato(r):
    """Il lavoro non e' partito perche' la sessione di origine e' aperta: dirlo
    e dare il messaggio da incollare li'. Codice di uscita 1: non e' partito."""
    print("non lanciato: " + r["piano"]["avviso"])
    if r.get("messaggio"):
        print("  messaggio da incollare nella sessione: " + r["messaggio"])
    print("  (per una copia della sessione: riprendi ID --background --copia)")
    return 1


@_con_rifiuti
def cmd_riprendi(args):
    from . import cantiere, riprendi
    v = _vista()
    conn = v.conn
    try:
        if args.annulla or args.backfill:
            # attribuzioni in blocco su tutte le sessioni: non da un nominato
            _solo_fuori_dai_nominati(v)
        if args.annulla:
            # LOTTO-L3-RITOCCO punto 8: prima si prendeva `Path(args.annulla).stem`
            # (pensato per chi incolla un percorso di log), ma un batch è solo un
            # nome ("backfill-<timestamp>"), non un file: `.stem` su un batch che
            # contenesse un punto lo avrebbe troncato in silenzio, e riscriveva la
            # stessa regola di validità di `riprendi._batch_valido` invece di
            # riusarla. Ora la stringa passa così com'è, e viene rifiutata subito
            # se non è un batch valido (vuoto, o con virgole/spazi: non sarebbe
            # annullabile).
            if not riprendi._batch_valido(args.annulla):
                print(f"batch non valido: {args.annulla!r} (vuoto, o con virgole/spazi)")
                return 1
            n = riprendi.annulla(conn, args.annulla)
            print(f"rimessi: {n}")
            return
        if args.backfill:
            batch = "backfill-" + store.now()
            esito = riprendi.backfill(conn, batch, secco=args.secco)
            print(f"batch {batch}: trovati {esito['trovati']}, non trovati {esito['non_trovati']}"
                  + (" (a secco: non ha scritto niente)" if args.secco else ""))
            return
        if not args.id:
            print("serve un id di task, oppure --backfill o --annulla BATCH")
            return 1
        v.oggetto(actions.task_get, args.id, "il task")
        task = actions.task_get(v.lettura, args.id)
        if not task:
            print(f"task {args.id} inesistente")
            return 1
        s = riprendi.stato(v.lettura, task)
        print(f"#{task['id']} {task['title']}  →  {s['stato']}: {s['motivo']}")
        if not args.apri:
            # cosa farebbe "--background" per questo task, detto prima
            p = riprendi.piano(v.lettura, s.get("agent"), s.get("session_id"),
                               s.get("cwd"), task.get("host") or "", args.copia,
                               task.get("project_key"))
            print("  in background: " + p["avviso"])
        if args.dove:
            print(f"  cwd: {s.get('cwd') or '(nessuna)'}")
        if args.apri:
            esito = riprendi.apri(task, conn)
            if esito.get("stato") == "viva":
                print(f"  messaggio (da mettere negli appunti a mano): {esito['messaggio']}")
            else:
                if esito.get("lanciato") is False:
                    # non e' partito niente: dirlo, non scrivere "lanciato"
                    print(f"  non lanciato: {esito.get('errore') or 'nessun terminale'}")
                    print(f"  da lanciare a mano: {esito.get('riga', '')}")
                    return 1
                print(f"  lanciato: {esito.get('riga', '')}")
                if esito.get("errore"):
                    print(f"  attenzione: {esito['errore']}")
            return
        if args.background:
            # Da qui il lavoro RESTA IN ATTESA del risultato: il lancio vive in
            # un thread di questo processo (vedi il docstring di cantiere.py),
            # e un comando che esce lo butta via insieme al suo agente.
            esito = riprendi.lancia(
                conn, task.get("title") or "", "", task.get("project_key"),
                args.istruzioni or "", s.get("agent") or task.get("agent") or "claude",
                args.scrive, None, task["id"], task=task, copia=args.copia,
                compartimento=v.tag, lett=v.lettura, attendi=True)
            if not esito.get("lanciato"):
                return _stampa_non_lanciato(esito)
            print(f"lancio #{esito['run']} · {esito['agente']} · {esito['modo']} · {esito['cwd']}")
            print("  " + esito["piano"]["avviso"])
            d = cantiere.dettaglio(conn, esito["run"])
            print(f"\n[{d['stato']}] {(d['esito'] or '')[:600]}")
            return
        argv = riprendi.comando(task, s, v.lettura)
        if argv:
            print("  comando: " + " ".join(argv))
        print("  messaggio: " + riprendi.messaggio(task))
    finally:
        v.chiudi()


def cmd_lanci(args):
    from . import cantiere
    vis = _vista()
    conn = vis.lettura
    try:
        if args.id:
            d = cantiere.dettaglio(conn, args.id)
            if not d:
                return print("lancio inesistente")
            print(f"#{d['id']} {d['agente']} {d['modo']} {d['stato']}  {d['cwd']}")
            print(f"log: {d['log']}")
            print()
            print(d["esito"] or "(nessun esito)")
            return
        for r in cantiere.elenco(conn, 20):
            durata = ""
            if r["inizio"] and r["fine"]:
                durata = f"  {r['fine'][11:19]}"
            print(f"#{r['id']:<4} {r['agente']:<7} {r['modo']:<9} {r['stato']:<10}"
                  f"{(r['task'] or r['prompt'][:50]).splitlines()[0][:50]}{durata}")
    finally:
        vis.chiudi()


def cmd_eventi(args):
    from . import eventi
    v = _vista()
    try:
        righe = (v.ombra.leggi_eventi(args.dopo, args.tipo, args.limite) if v.attiva
                 else eventi.leggi(args.dopo, args.tipo, args.limite))
    finally:
        v.chiudi()
    for e in righe:
        # Il progetto e l'agente sono la metà del valore di un evento: senza,
        # chi legge deve andare a cercarsi da solo di cosa si parlava.
        coda = " · ".join(x for x in (e.get("progetto"),
                                      (e.get("dati") or {}).get("agente")) if x)
        print(f"{e['ts'][:19]}  {e['tipo']:<22} {e['titolo'][:46]:<46}  "
              f"{coda:<24}  {e['id']}")


def _leggi_json(percorso):
    testo = sys.stdin.read() if percorso == "-" else open(percorso, encoding="utf-8").read()
    try:
        return json.loads(testo)
    except ValueError as exc:
        raise actions.BadInput(f"non e' JSON: {exc}")


@_con_rifiuti
def cmd_pagina(args):
    """La pagina da terminale: le stesse cose dell'azione MCP `pagina`, piu' esportare,
    importare, i blocchi e le parole che non devono comparire."""
    from . import pagina, recap, sessione
    azione = args.azione or "leggi"
    if azione == "nascondi":
        cfg = config.load_config()
        parole = [p for p in cfg.get("parole_escluse") or [] if isinstance(p, str)]
        for p in args.cosa:
            if args.togli:
                parole = [x for x in parole if x.casefold() != p.casefold()]
            elif p.casefold() not in [x.casefold() for x in parole]:
                parole.append(p)
        if args.cosa:
            cfg["parole_escluse"] = parole
            config.save_config(cfg)
        print(f"{len(parole)} parole che non compaiono mai nelle pagine")
        return 0
    v = _vista()
    try:
        chiave = args.pagina or ("progetto:" + str(v.progetto(args.progetto, esiste=True, chiave=True))
                                 if args.progetto and azione != "scrivi" else "oggi")
        if azione == "leggi":
            d = pagina.componi(v.lettura, chiave, recap.lang_or_default(args.lang))
            print(json.dumps(d, ensure_ascii=False, indent=2) if args.json else pagina.in_testo(d))
        elif azione == "scrivi":
            try:
                s = sessione.corrente(argv=[])
            except Exception:
                s = {}
            campi = _leggi_json(args.da) if args.da else {}
            for c in args.cosa:
                nome, uguale, valore = c.partition("=")
                if not uguale:
                    raise actions.BadInput(f"si scrive campo=valore, non {c!r}")
                campi[nome.replace("-", "_")] = json.loads(valore) \
                    if nome in ("parti", "pesi", "conferma") else valore
            pid = v.progetto(args.progetto, esiste=bool(args.progetto))
            riga = store.get_project(v.conn, pid) if pid else None
            if args.progetto and riga is None:
                raise actions.BadInput(f"progetto '{args.progetto}' inesistente")
            campi.setdefault("autore", pagina.firma(v.conn, s) if s.get("session_id") else "tu")
            x = pagina.scrivi(v.conn, campi.pop("tipo", None) or args.tipo, pagina=chiave,
                              project_id=riga["id"] if riga else None,
                              sessione=s.get("session_id") or "", agente=s.get("agent") or "",
                              cwd=s.get("cwd") or "", compartimento=v.tag, **campi)
            print(f"{x['tipo']} n. {x['id']}: {x['titolo']}")
        elif azione in ("togli", "fatta", "riapri"):
            for i in args.cosa:
                v.oggetto(pagina.voce, int(i), "la voce")
                x = pagina.segna(v.conn, int(i), {"togli": "tolta", "fatta": "fatta",
                                                  "riapri": "aperta"}[azione])
                print(f"n. {x['id']}: {x['stato']}")
        elif azione in ("rispondi", "annulla"):
            if not args.cosa:
                raise actions.BadInput("serve il numero della decisione")
            vid = int(args.cosa[0])
            v.oggetto(pagina.voce, vid, "la voce")
            x = pagina.annulla(v.conn, vid) if azione == "annulla" else pagina.rispondi(
                v.conn, vid, (args.cosa[1:] or [""])[0], " ".join(args.cosa[2:]), subito=True)
            print(f"n. {vid}: {x['stato']}" + (f", {x['recapito']}" if x["recapito"] else "")
                  + f" · {x['dati'].get('domanda', '')}")
        elif azione == "esporta":
            print(json.dumps(pagina.esporta(v.lettura, chiave), ensure_ascii=False, indent=2))
        elif azione == "importa":
            e = pagina.importa(v.conn, _leggi_json((args.cosa or ["-"])[0]), args.pagina,
                               compartimento=v.tag)
            print(f"{e['voci']} voci in {e['pagina']}")
        elif azione == "blocchi":
            d = pagina.imposta(v.conn, chiave, args.cosa or None, args.modello, compartimento=v.tag) \
                if args.cosa or args.modello else dict(zip(
                    ("modello", "titolo", "blocchi"), pagina._definizione(v.lettura, chiave)))
            print(d["modello"] + ": " + ", ".join(b["tipo"] for b in d["blocchi"]))
    finally:
        v.chiudi()
    return 0


@_con_rifiuti
def cmd_riepiloghi(args):
    """L'interruttore dei riepiloghi scritti da un modello, e quanto sono costati."""
    from . import recap, riepiloghi
    if args.azione in ("acceso", "spento") or args.modello or args.quando:
        riepiloghi.imposta(acceso={"acceso": True, "spento": False}.get(args.azione),
                           modello=args.modello, quando=args.quando)
    v = _vista()
    try:
        if args.azione == "scrivi":
            riepiloghi.scrivi_adesso(v.lettura, recap.lang_or_default())
        s = riepiloghi.stato(v.conn)
    finally:
        v.chiudi()
    print(f"riepiloghi {'accesi' if s['acceso'] else 'spenti'} · {s['modello']} · {s['quando']}")
    u, w = s["ultimo"], s["settimana"]
    if u:
        print(f"ultimo: {u['quando']}, {u['token_in']} token letti e {u['token_out']} scritti"
              + (f", {u['dollari']:.4f} $ a listino" if u["dollari"] is not None else "")
              + ("" if u["esito"] == "ok" else f" · NON riuscito: {u['esito']}"))
    print(f"sette giorni: {w['volte']} volte, {w['dollari']:.4f} $ a listino")
    return 0


def cmd_misura_hook(args):
    """Quanti byte scrivono gli hook di Plancia nel contesto (plancia/misura_hook.py).
    Esce con 1 se un evento supera il suo tetto."""
    from . import misura_hook
    righe = misura_hook.misura(cwd=args.cwd)
    print(misura_hook.testo(righe))
    t = misura_hook.totali(righe)
    return 1 if any(t[n] > tetto for n, tetto in misura_hook.TETTI.items()) else 0


def cmd_riordina(args):
    from pathlib import Path
    from . import riordina
    v = _vista()
    conn = v.conn
    try:
        if args.applica or args.annulla:
            # cambia i padri di progetti in blocco: non dalla sessione di un nominato
            _solo_fuori_dai_nominati(v)
        if args.proponi:
            # la proposta legge dalle viste: chi guarda da un compartimento non
            # vede i progetti degli altri
            percorso, righe = riordina.proponi(v.lettura, dove=args.dove)
            conteggi = {}
            for r in righe:
                conteggi[r["regola"]] = conteggi.get(r["regola"], 0) + 1
            print(f"scritto: {percorso}")
            for regola in ("path", "repo", "prefisso"):
                if conteggi.get(regola):
                    print(f"  {regola}: {conteggi[regola]}")
            print(f"  nessuna: {conteggi.get('nessuna', 0)}")
        elif args.mostra:
            try:
                righe = riordina.carica(args.mostra)
            except FileNotFoundError:
                print(f"file non trovato: {args.mostra}")
                # Difetto minore segnalato dal tester di L1-RIORDINA: usciva
                # con 0 (successo) anche quando il file non c'era. `main()`
                # fa `args.func(args) or 0`: senza un valore vero qui, None
                # diventa 0 e uno script che controlla l'uscita non si accorge
                # che il comando non ha fatto niente.
                return 1
            except riordina.FileNonValido as exc:
                print(f"file non valido: {exc}")
                return 1
            print(riordina.tabella(righe) if righe else "nessuna riga")
        elif args.applica:
            try:
                esito = riordina.applica(conn, args.applica,
                                         resto_in_cartelle_viste=args.resto_in_cartelle_viste)
            except FileNotFoundError:
                print(f"file non trovato: {args.applica}")
                return 1
            except riordina.FileNonValido as exc:
                print(f"file non valido: {exc}")
                return 1
            print(f"applicate: {esito['applicate']}  rifiutate: {esito['rifiutate']}")
            if esito["stati"] or esito["inglobati"] or esito["invariate"]:
                print(f"  stati cambiati: {esito['stati']}  inglobati: {esito['inglobati']}  "
                      f"invariate: {esito['invariate']}")
            for r in esito["inglobati_senza_padre"]:
                print(f"  inglobato senza padre {r['chiave']} -> {r['destinazione']}: "
                      f"{r['motivo']} (stato e nota scritti)")
            for r in esito["dettagli_rifiutate"]:
                print(f"  rifiutata {r['chiave']} -> {r['padre']}: {r['motivo']}")
            if esito["rifiutate"]:
                # uno script che guarda l'uscita deve accorgersi che qualcosa
                # non e' stato applicato
                return 1
        elif args.annulla:
            # Accetta sia il nome del batch (mappa4) sia il percorso del file
            # (mappa4.json, o l'intero percorso di --dove): lo stem è quello
            # che --applica ha usato come batch, ma è più naturale ripassare
            # d'istinto lo stesso file o nome che si è appena visto.
            n = riordina.annulla(conn, Path(args.annulla).stem)
            print(f"rimesse: {n}")
    finally:
        v.chiudi()


def cmd_projects(args):
    v = _vista()
    conn = v.lettura
    try:
        rows = conn.execute(
            "SELECT p.*, (SELECT COUNT(*) FROM tasks t WHERE t.project_id=p.id "
            "AND t.status IN ('aperto','in corso','bloccato')) AS task_aperti "
            "FROM projects p WHERE hidden=0 ORDER BY pinned DESC, priority, last_activity DESC"
        ).fetchall()
        for p in rows:
            print(f"{p['status'][:8]:<9} {p['key']:<22} {p['name'][:38]:<39} "
                  f"{p['task_aperti'] or '':<3} {(p['last_activity'] or '')[:10]}")
    finally:
        v.chiudi()


def cmd_sessioni(args):
    """Il catalogo delle sessioni, raggruppato per il progetto vero.

    Il progetto e' quello su cui la sessione ha lavorato, che non e' sempre
    quello della cartella da cui e' stata aperta: la tilde in fondo alla riga
    segna le sessioni attribuite guardando i percorsi che hanno toccato.
    """
    vis = _vista()
    conn = vis.lettura
    try:
        sql = ("SELECT s.session_id, s.started_at, COALESCE(s.agent,'claude') AS agente, "
               "s.n_user, s.first_prompt, s.title, s.dedotto_da, s.dir_dedotta, "
               "COALESCE(p.name, 'Senza progetto') AS progetto "
               "FROM sessions s LEFT JOIN projects p ON p.id=s.project_id WHERE 1=1")
        params = []
        if not args.tutte:
            sql += " AND " + store.visibile("s")
        if args.progetto:
            riga = store.get_project(conn, args.progetto)
            if riga is None:
                return print(f"nessun progetto che assomigli a «{args.progetto}»")
            sql += " AND s.project_id=?"
            params.append(riga["id"])
        if args.giorni:
            limite = (datetime.now(timezone.utc) - timedelta(days=args.giorni)
                      ).strftime("%Y-%m-%dT%H:%M:%SZ")
            sql += " AND s.started_at > ?"
            params.append(limite)
        righe = conn.execute(sql + " ORDER BY s.started_at DESC", params).fetchall()
        if not righe:
            return print("nessuna sessione")

        gruppi = {}
        for r in righe:
            gruppi.setdefault(r["progetto"], []).append(r)
        dedotte = 0
        for progetto, elenco in sorted(
                gruppi.items(), key=lambda kv: kv[1][0]["started_at"] or "", reverse=True):
            print(f"\n{progetto}  ({len(elenco)})")
            for r in elenco:
                testo = " ".join((r["title"] or r["first_prompt"] or "").split())
                if len(testo) > 70:
                    testo = testo[:69] + "…"
                marchio = ""
                if r["dedotto_da"] == "percorsi":
                    marchio, dedotte = " ~", dedotte + 1
                print(f"  {(r['started_at'] or '')[:10]}  {r['agente']:<7} "
                      f"{r['session_id'][:8]}  {r['n_user'] or 0:>4}  "
                      f"{testo:<70}{marchio}".rstrip())
        print(f"\n{len(righe)} sessioni"
              + (f", {dedotte} col progetto dedotto dai percorsi (~)" if dedotte else ""))
        if not args.tutte:
            print("le chiamate interne e le sessioni temporanee sono fuori: --tutte le mostra")
    finally:
        vis.chiudi()


def _colora(frammento: str, tinta: bool) -> str:
    """I marcatori di FTS5 diventano grassetto, o spariscono se non c'è un tty."""
    frammento = " ".join((frammento or "").split())
    if not tinta:
        return frammento.replace("«", "").replace("»", "")
    return frammento.replace("«", "\033[1;33m").replace("»", "\033[0m")


def cmd_search(args):
    """Cerca nei turni prima che nelle schede, e stampa dove riaprire.

    Il percorso e la riga escono nel formato `file:riga` di proposito: si
    incollano in un editor e si apre il punto esatto, che è la differenza fra
    una ricerca e un riassunto.
    """
    from . import compartimenti_viste as viste, turni
    v = _vista()
    conn = v.lettura
    tinta = sys.stdout.isatty()
    q = " ".join(args.query)
    try:
        if v.attiva:
            # l'indice dei turni e quello delle schede non si filtrano con una
            # vista: il filtro sta dentro la query (compartimenti_viste)
            trovati, _ = viste.cerca_turni(conn, v.ombra, q, args.limit, args.project)
        else:
            trovati = turni.cerca(conn, q, limit=args.limit, progetto=args.project)
        for t in trovati:
            chi = "tu" if t["ruolo"] == "user" else "claude"
            testa = f"{chi:<7} {t['progetto'] or '-'}"
            if tinta:
                testa = f"\033[2m{testa}\033[0m"
            print(testa)
            print(f"        {_colora(t['frammento'], tinta)}")
            dove = f"{t['percorso']}:{t['riga']}"
            print(f"        \033[2m{dove}\033[0m" if tinta else f"        {dove}")
            print()

        if args.project and not trovati:
            if v.attiva:
                # le etichette dell'indice sono di tutti: si elencano i progetti
                # che chi guarda vede
                noti = ", ".join(r[0] for r in conn.execute(
                    "SELECT key FROM projects WHERE hidden=0 ORDER BY last_activity DESC "
                    "LIMIT 8"))
            else:
                noti = ", ".join(p["progetto"] for p in turni.progetti(conn)[:8])
            print(f"nessun turno in «{args.project}». Etichette note: {noti}")
            return

        # Le schede (task, commit, memorie) non sanno del filtro progetto, e
        # stamparle lo stesso farebbe sembrare che il filtro non abbia funzionato.
        if args.project:
            return
        schede = (viste.cerca_schede(conn, v.ombra, q, 5) if v.attiva
                  else store.search(conn, q, 5))
        if schede:
            if trovati:
                print("nelle schede:")
            for hit in schede:
                print(f"{hit['kind']:<10} {(hit['title'] or '')[:70]}")
                if hit.get("snip"):
                    print(f"           {_colora(hit['snip'], tinta)[:100]}")
        elif not trovati:
            print("nessun risultato")
    finally:
        v.chiudi()


def cmd_ricorda(args):
    """Mostra cosa il richiamo direbbe a Claude su questa frase, e perché.

    Serve a fidarsi. Il richiamo scrive nel contesto senza chiedere il permesso
    e senza farsi vedere: se non c'è un modo di guardarlo da fuori, l'unico modo
    di accorgersi che sbaglia è insospettirsi delle risposte, che è tardi.
    """
    from . import compartimenti_viste as viste, richiamo
    conn = richiamo.apri_ro()
    if conn is None:
        print("archivio non ancora creato: lancia `plancia sync`")
        return
    tinta = sys.stdout.isatty()
    testo = " ".join(args.testo)
    try:
        # con i compartimenti: solo le memorie di chi lancia, come il richiamo
        # vero (viste temporanee sulla connessione, filtro dentro la query)
        ambito = viste.attivo()
        if ambito is not None:
            visore = viste.visore_cli(ambito)
            if visore == viste.INCERTO:
                sys.exit(viste.MSG_INCERTO)
            viste.applica(conn, ambito, visore, solo=("knowledge",))
        vis = ambito is not None
        if args.tutto:
            trovati = richiamo.cerca(conn, testo, soglia=0.0, limite=12,
                                     tipi=None if args.progetti else richiamo.TIPI_TRASVERSALI,
                                     solo_visibili=vis)
        else:
            trovati = richiamo.cerca(conn, testo, escludi_scope=richiamo.cartella_sessione(os.getcwd()),
                                     tipi=None if args.progetti else richiamo.TIPI_TRASVERSALI,
                                     solo_visibili=vis)
    finally:
        conn.close()

    termini = richiamo.parole(testo)
    if len(termini) < 2:
        print("frase troppo corta o troppo comune: il richiamo tace")
        return
    if tinta:
        print(f"\033[2mcercate: {' '.join(termini)}\033[0m")
    else:
        print(f"cercate: {' '.join(termini)}")

    if not trovati:
        print(f"\nniente sopra la soglia ({richiamo.SOGLIA}): il richiamo tace.")
        print("`--tutto` mostra anche quello che ha scartato.")
        return

    print()
    for t in trovati:
        segno = "→" if t["punteggio"] >= richiamo.SOGLIA else " "
        testa = f"{segno} {t['punteggio']:6.2f}  {t['nome']}"
        print(f"\033[1m{testa}\033[0m" if tinta else testa)
        riga = f"         {t['tipo']} · scritta in {richiamo._dove(t['scope'])}"
        print(f"\033[2m{riga}\033[0m" if tinta else riga)
        if t["descrizione"]:
            print(f"         {t['descrizione'][:100]}")
    if not args.tutto:
        print(f"\n{len(trovati)} in contesto. `--tutto` mostra anche gli scartati.")


def cmd_esporta(args):
    """Scrive il cervello in un file solo, da consegnare a mano al telefono.

    Non manda niente da nessuna parte: fa un file e ti dice dov'è. Il passaggio
    al telefono lo fai tu, con AirDrop o dal Wi-Fi di casa, e in tutt'e due i
    casi il file non tocca internet.
    """
    from pathlib import Path
    from . import compartimenti_viste as viste, esporta as _esp
    v = _vista()
    try:
        if args.dove:
            dove = Path(args.dove).expanduser()
        elif v.attiva:
            # un file per compartimento: uno solo, di tutti, lo leggerebbe chiunque
            dove = Path(viste.file_compartimento(str(config.DATA_DIR), "memoria",
                                                 v.visore, "html"))
        else:
            dove = config.DATA_DIR / "memoria.html"
        # il cervello di chi lancia: le viste tolgono la memoria, i progetti e i
        # task degli altri compartimenti
        percorso, peso, quante = _esp.esporta(dove, conn=v.lettura if v.attiva else None)
    finally:
        v.chiudi()
    print(f"{quante} memorie · {peso / 1024:.0f} KB")
    print(percorso)
    print("\nsul telefono: AirDrop questo file, poi aprilo e «Aggiungi a schermata Home».")
    print("vive lì e non chiede niente alla rete. per aggiornarlo, rifallo e rimandalo.")
    if args.apri:
        # `open -R` su macOS, `os.startfile` su Windows, `xdg-open` su Linux: dove
        # non si riesce il file c'e' lo stesso, e lo si dice senza un traceback
        from . import piattaforma
        aperto, perche = piattaforma.apri_file(percorso)
        if not aperto:
            print(f"non sono riuscito ad aprirlo: {perche}", file=sys.stderr)


def cmd_init(args):
    from . import init_seed, ingest
    v = _vista()
    try:
        # semina i progetti da tutti i dati della macchina: non da un nominato
        _solo_fuori_dai_nominati(v)
    finally:
        v.chiudi()
    progetti = init_seed.raccogli()
    for p in sorted(progetti.values(), key=lambda x: x["key"]):
        pezzi = ", ".join(f"{k}: {len(v)}" for k, v in p["links"].items())
        print(f"  {p['key']:<28} {pezzi}")
    print(init_seed.scrivi(progetti, forza=args.force))
    if not args.no_sync:
        print("rileggo le fonti…")
        res = ingest.sync()
        print(", ".join(f"{k} {v}" for k, v in res.items()))


def cmd_install(args):
    from . import setup_claude
    for line in setup_claude.install_all():
        print("·", line)
    print("\nOra: `plancia sync` e poi `plancia serve --open`.")
    print("Le sessioni di Claude Code già aperte vanno riavviate per vedere i tool plancia_*.")
    from . import piattaforma
    if piattaforma.nome() != piattaforma.MAC:
        print("Su Windows e Linux la dashboard si apre nel browser: "
              f"http://127.0.0.1:{config.load_config().get('port', config.DEFAULT_PORT)}")


def cmd_uninstall(args):
    from . import setup_claude
    for line in setup_claude.uninstall_all():
        print("·", line)


def cmd_autostart(args):
    from . import setup_claude
    print(setup_claude.autostart_on() if args.stato == "on" else setup_claude.autostart_off())


def cmd_daily(args):
    from . import setup_claude
    if args.stato == "off":
        print(setup_claude.recap_daily_off())
        return
    print(setup_claude.recap_daily_on(args.ora, voce=args.voce))


def cmd_flusso(args):
    """Da dove arrivano i dati, quanto sono freschi e quanto costa aggiornarli."""
    from . import codex, ingest
    vis = _vista()
    conn = vis.lettura
    try:
        drive = ingest.drive_root()
        fonti = [
            ("sessioni Claude", str(config.CLAUDE_PROJECTS / "*/*.jsonl"), "caldo",
             conn.execute("SELECT COUNT(*) FROM sessions WHERE agent='claude'").fetchone()[0]),
            ("sessioni Codex", str(codex.SESSIONI), "caldo",
             conn.execute("SELECT COUNT(*) FROM sessions WHERE agent='codex'").fetchone()[0]),
            ("coda degli hook", str(config.QUEUE_FILE), "caldo",
             conn.execute("SELECT COUNT(*) FROM events WHERE source='hook'").fetchone()[0]),
            ("memoria", str(config.CLAUDE_PROJECTS / "*/memory"), "freddo",
             conn.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0]),
            ("skill e plugin", str(config.CLAUDE_SKILLS), "freddo",
             conn.execute("SELECT COUNT(*) FROM capabilities").fetchone()[0]),
            ("GitHub", "gh repo list", "freddo",
             conn.execute("SELECT COUNT(*) FROM repos").fetchone()[0]),
            ("git locale", ", ".join(config.load_config().get("code_roots", [])) +
             (f", {drive}" if drive else ""), "freddo",
             conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0]),
        ]
        print("FONTE                DOVE                                     GIRO     RIGHE")
        for nome, dove, giro, n in fonti:
            print(f"{nome:<20} {dove[-40:]:<40} {giro:<8} {n:>6}")
        print()
        print("  fonti → sync → SQLite → briefing.md, riepilogo, API, voce")
        print()
        for chiave, etichetta in (("last_sync_caldo", "ultimo giro caldo"),
                                  ("last_sync_freddo", "ultimo giro freddo")):
            print(f"  {etichetta}: {store.get_meta(conn, chiave, 'mai')}")
        print(f"  riepilogo in cache: {'sì' if store.get_meta(conn, 'recap_testo') else 'no'}")
        from . import agente
        print(f"  processo Claude caldo: {agente.stato() or 'nessuno'}")
    finally:
        vis.chiudi()


def cmd_esclusi(args):
    from . import esclusi
    cfg = config.load_config_verificata()
    if not cfg.get("esclusi_ok", True):
        print(f"config.json non valido: {cfg.get('esclusi_errore')}")
        print("fail-closed: nessun conteggio, nessuna pulizia, i dati non sono affidabili "
              "finché il file non torna a leggersi e a validare.")
        return
    cartelle = cfg.get("cartelle_escluse") or []
    sessioni = cfg.get("sessioni_escluse") or []
    print("cartelle escluse:")
    for c in cartelle:
        print(f"  {c}")
    if not cartelle:
        print("  (nessuna)")
    print("sessioni escluse:")
    for s in sessioni:
        print(f"  {s}")
    if not sessioni:
        print("  (nessuna)")

    conn = store.connect()
    store.init_db(conn)
    try:
        escl = esclusi.carica(cfg, conn=conn)
        conteggi = esclusi.conta(conn, escl) if args.prova else esclusi.purga(conn, escl)
    finally:
        conn.close()
    etichetta = "righe che la pulizia toglierebbe" if args.prova else "righe tolte"
    print(f"{etichetta}:")
    if not conteggi:
        print("  (niente da fare: nessuna cartella o sessione esclusa)")
    for chiave, n in conteggi.items():
        print(f"  {chiave}: {n}")


def cmd_guardiano(args):
    """Il registro e lo stato del guardiano dei compartimenti (sola lettura:
    non scrive config.json ne' il registro)."""
    from . import piattaforma
    if not piattaforma.compartimenti_supportati():
        print(piattaforma.NOTA_COMPARTIMENTI_WINDOWS)
        return 0
    dati = str(config.DATA_DIR)
    try:
        from . import compartimenti
    except Exception as exc:  # noqa: BLE001 - il modulo non si importa: lo diciamo
        # Lo stesso guasto che spegne l'hook (`guardiano-non-parte`): il registro si
        # legge a mano, senza il modulo, e si mostrano le righe di quel guasto.
        print(f"ATTENZIONE: plancia/compartimenti.py non si importa "
              f"({type(exc).__name__}: {exc}): il guardiano non parte, i "
              "compartimenti non sono protetti")
        righe = []
        try:
            with open(os.path.join(dati, "guardiano.log"), "r", encoding="utf-8") as f:
                for linea in f:
                    try:
                        d = json.loads(linea)
                    except ValueError:
                        continue
                    if isinstance(d, dict) and d.get("esito") == "guardiano-non-parte":
                        righe.append(d)
        except OSError:
            pass
        for d in righe[-3:]:
            print("  %s  %s" % (str(d.get("ts", "?")).replace("T", " ").rstrip("Z"),
                                d.get("motivo") or ""))
        return 1
    if args.registro is not None:
        righe = compartimenti.leggi_registro(dati, args.registro)
        if not righe:
            print("(registro vuoto)")
        for r in righe:
            print("%s  %-14s  [%s] %s  %s  %s" % (
                str(r.get("ts", "?")).replace("T", " ").rstrip("Z"),
                r.get("esito", "?"), r.get("compartimento") or "-",
                r.get("strumento") or "-", r.get("bersaglio") or "-",
                r.get("motivo") or ""))
        return
    st = compartimenti.stato(dati)
    print(f"modalita: {st['modo']}")
    if st["non_parte"]["righe"]:
        u = st["non_parte"]["ultima"] or {}
        print("ATTENZIONE: il guardiano NON PARTE (%d volte nelle ultime 24 ore, "
              "ultima %s: %s): non protegge nessuna sessione finche' non si ripara"
              % (st["non_parte"]["righe"],
                 str(u.get("ts", "?")).replace("T", " ").rstrip("Z"),
                 u.get("motivo") or ""))
    if st["config"] == "rotta":
        print(f"{st['errore']}: "
              + ("uso l'ultima config valida" if st["usa_copia"]
                 else "nessuna copia valida, solo-registro per tutti"))
    if st["condivise"]:
        print(f"cartelle di codice condivise: {st['condivise']}")
    print("compartimenti:")
    if not st["compartimenti"]:
        print("  (nessuno)")
    for c in st["compartimenti"]:
        if c["nome"] == "predefinito":
            print(f"  predefinito: {c['divieti']} divieti, {c['comandi_vietati']} "
                  f"comandi vietati, manifesto {'si' if c['manifesto'] else 'no'}")
        else:
            print(f"  {c['nome']}: {c['cartelle']} cartelle, {c['sessioni']} sessioni, "
                  f"{c['drive_ids']} id Drive")
    r = st["registro_24h"]
    print(f"registro, ultime 24 ore: {r['negato'] + r['avrebbe-negato'] + r['altro']} righe "
          f"({r['negato']} negate, {r['avrebbe-negato']} avrebbe-negato, {r['altro']} note)")


def cmd_doctor(args):
    from . import setup_claude
    for line in setup_claude.doctor():
        print(line)


def cmd_open(args):
    port = config.load_config().get("port", config.DEFAULT_PORT)
    webbrowser.open(f"http://127.0.0.1:{port}")


def cmd_config(args):
    if args.chiave and args.valore is not None:
        # un config.json che esiste e non si legge non si riscrive: load_config()
        # tornerebbe i default e la scrittura cancellerebbe guardiano,
        # compartimenti ed esclusioni (vedi config.save_config)
        errore = config.config_illeggibile()
        if errore:
            print(f"config: {errore}: non scrivo niente, riparalo a mano",
                  file=sys.stderr)
            return 2
    cfg = config.load_config()
    if args.chiave:
        value = args.valore
        if value is not None:
            try:
                value = json.loads(value)
            except Exception:
                pass
            if args.chiave == "guardiano":
                # Un valore fuori dai tre modi si degrada in silenzio (il
                # guardiano lo tratta come config rotta): meglio rifiutarlo qui.
                from .compartimenti import MODI
                modo = value.strip().lower() if isinstance(value, str) else None
                if modo not in MODI:
                    print("guardiano: valore non valido %r: i modi sono %s"
                          % (args.valore, ", ".join(MODI)), file=sys.stderr)
                    return 2
                value = modo
            elif args.chiave == "condivise":
                # una lista di cartelle assolute; mai la cartella dei dati (l'hook
                # la ignorerebbe con una nota: meglio dirlo subito)
                if not (isinstance(value, list)
                        and all(isinstance(x, str) and x for x in value)):
                    print("condivise: serve una lista di cartelle, per esempio "
                          "'[\"/percorso/della/cartella\"]'", file=sys.stderr)
                    return 2
                from .compartimenti import cartella_claude, voce_condivisa_vietata
                for x in value:
                    perche = voce_condivisa_vietata(x, str(config.DATA_DIR),
                                                    cartella_claude())
                    if perche:
                        print("condivise: %r %s" % (x, perche), file=sys.stderr)
                        return 2
            cfg[args.chiave] = value
            config.save_config(cfg)
        print(f"{args.chiave} = {cfg.get(args.chiave)}")
    else:
        print(json.dumps(cfg, indent=2, ensure_ascii=False))


def build_parser():
    p = argparse.ArgumentParser(prog="plancia", description="Centro di controllo del lavoro con l'IA")
    p.add_argument("--version", action="version", version=f"plancia {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="comando")

    s = sub.add_parser("serve", help="avvia la dashboard locale")
    s.add_argument("--port", type=int)
    s.add_argument("--open", action="store_true", help="apre il browser")
    s.add_argument("--no-sync", action="store_true",
                   help="nessun sync automatico, né all'avvio né periodico")
    s.set_defaults(func=cmd_serve)

    s = sub.add_parser("sync", help="rilegge sessioni, memoria, repo")
    s.add_argument("--full", action="store_true", help="rilegge i transcript da capo")
    s.add_argument("--skip-git", action="store_true", help="salta GitHub e git locale")
    s.add_argument("--modo", choices=["tutto", "caldo", "freddo"], default="tutto",
                   help="caldo: solo sessioni e hook. freddo: memoria, repo, indice")
    s.add_argument("--riattribuisci", action="store_true",
                   help="ricalcola il progetto di tutte le sessioni dai percorsi toccati")
    s.set_defaults(func=cmd_sync)

    s = sub.add_parser("mcp", help="server MCP su stdio (lo lancia Claude Code)")
    s.set_defaults(func=cmd_mcp)

    s = sub.add_parser("briefing", help="stampa il briefing")
    s.add_argument("--project")
    s.set_defaults(func=cmd_briefing)

    s = sub.add_parser("task", help="task da terminale")
    s.add_argument("azione", nargs="?", default="list", choices=["list", "add", "done"])
    s.add_argument("testo", nargs="*")
    s.add_argument("--project")
    s.add_argument("--priority", type=int, default=2)
    s.add_argument("--due")
    s.add_argument("--status", default="aperti")
    s.set_defaults(func=cmd_task)

    s = sub.add_parser("recap", help="riepilogo della giornata, anche a voce")
    s.add_argument("--lang")
    s.add_argument("--day", help="AAAA-MM-GG, default oggi")
    s.add_argument("--engine", choices=["claude", "template"])
    s.add_argument("--speak", action="store_true", help="leggilo ad alta voce")
    s.add_argument("--notify", action="store_true", help="mandalo come notifica")
    s.add_argument("--daily", action="store_true", help="modalità automatica")
    s.add_argument("--voce", choices=["auto", "kokoro", "voicebox", "say"])
    s.add_argument("--background", action="store_true", help="non aspettare la fine")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_recap)

    s = sub.add_parser("pagina", help="la pagina del giorno: leggere, scrivere, rispondere")
    s.add_argument("azione", nargs="?", choices=[
        "leggi", "scrivi", "togli", "fatta", "riapri", "rispondi", "annulla", "esporta",
        "importa", "blocchi", "nascondi"])
    s.add_argument("cosa", nargs="*", help="scrivi: campo=valore ... · togli, fatta, riapri: i "
                   "numeri · rispondi: numero si|no|cambia [nota] · importa: il file (- per lo "
                   "stdin) · blocchi: i tipi in ordine · nascondi: le parole")
    s.add_argument("--tipo", help="scrivi: decisioni, una_cosa, da_provare, scadenze, mosse, "
                   "consumi, idee o testo")
    s.add_argument("--da", help="scrivi: un file JSON con i campi (- per lo stdin)")
    s.add_argument("--pagina", help="oggi (di serie), settimana, progetto:<chiave>")
    s.add_argument("--progetto")
    s.add_argument("--modello", choices=["giornata", "progetto", "settimana"])
    s.add_argument("--togli", action="store_true", help="nascondi: toglie le parole dall'elenco")
    s.add_argument("--lang")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_pagina)

    s = sub.add_parser("riepiloghi", help="i riepiloghi scritti da un modello: acceso o "
                       "spento, e quanto costano")
    s.add_argument("azione", nargs="?", choices=["stato", "acceso", "spento", "scrivi"])
    s.add_argument("--modello", choices=["haiku", "sonnet", "opus"])
    s.add_argument("--quando", choices=["mano", "giorno", "cambiamento"])
    s.set_defaults(func=cmd_riepiloghi)

    s = sub.add_parser("ask", help="domanda sul tuo lavoro, risposta da Claude")
    s.add_argument("domanda", nargs="+")
    s.add_argument("--lang")
    s.add_argument("--speak", action="store_true")
    s.add_argument("--voce", choices=["auto", "kokoro", "voicebox", "say"])
    s.add_argument("--background", action="store_true")
    s.set_defaults(func=cmd_ask)

    # spento di serie (config.json, "jarvis"): senza `help` non compare nell'elenco dei comandi
    s = sub.add_parser("jarvis")
    s.add_argument("frase", nargs="+")
    s.add_argument("--lang")
    s.add_argument("--speak", action="store_true")
    s.set_defaults(func=cmd_jarvis)

    s = sub.add_parser("say", help="leggi una frase con la voce configurata")
    s.add_argument("testo", nargs="+")
    s.add_argument("--lang")
    s.add_argument("--voce", choices=["auto", "kokoro", "voicebox", "say"])
    s.set_defaults(func=cmd_say)

    s = sub.add_parser("voice", help="stato della voce, elenco voci, prova")
    s.add_argument("azione", nargs="?", default="stato", choices=["stato", "voci", "prova"])
    s.add_argument("--lang")
    s.add_argument("--voce", choices=["auto", "kokoro", "voicebox", "say"])
    s.set_defaults(func=cmd_voice)

    s = sub.add_parser("voce", help="Kokoro, una voce neurale locale: installa e prova")
    sv = s.add_subparsers(dest="azione", required=True)
    i = sv.add_parser("installa", help="crea l'ambiente Python e scarica i modelli (dice prima "
                                       "quanto scarica e chiede conferma)")
    i.add_argument("--si", action="store_true", help="procede senza chiedere conferma")
    i.add_argument("--python", help="il Python (fra 3.10 e 3.13) con cui creare l'ambiente")
    pv = sv.add_parser("prova", help="dice quale motore neurale parlerebbe e perche', senza suonare")
    pv.add_argument("--lang")
    pv.add_argument("--carica", action="store_true",
                    help="avvia Kokoro e sintetizza una frase in un file (non la suona)")
    s.set_defaults(func=cmd_voce)

    s = sub.add_parser("misura-hook", help="quanti byte scrivono gli hook di Plancia nel contesto di una sessione")
    s.add_argument("--cwd", help="la cartella della sessione da simulare (di serie quella corrente)")
    s.set_defaults(func=cmd_misura_hook)

    s = sub.add_parser("riordina", help="propone, applica e annulla il riordino: padri, stati, inglobamenti")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--proponi", action="store_true", help="calcola la mappa e la scrive in un file")
    g.add_argument("--mostra", metavar="FILE", help="stampa in tabella la mappa di un file (padri, stati, inglobamenti)")
    g.add_argument("--applica", metavar="FILE", help="applica la mappa di un file: padri, stati, inglobamenti (un batch)")
    g.add_argument("--annulla", metavar="BATCH", help="rimette padre, stato e note di prima di un'applicazione")
    s.add_argument("--dove", help="dove scrivere il JSON di --proponi "
                                  "(default ~/.plancia/riordino/<data>.json)")
    s.add_argument("--resto-in-cartelle-viste", action="store_true",
                   help="con --applica: chi non ha un padre proposto finisce sotto "
                        "'cartelle-viste' invece di restare com'era")
    s.set_defaults(func=cmd_riordina)

    s = sub.add_parser("projects", help="elenco progetti")
    s.set_defaults(func=cmd_projects)

    s = sub.add_parser("sessioni", help="il catalogo delle sessioni, per progetto")
    s.add_argument("--progetto", help="solo quelle di un progetto")
    s.add_argument("--giorni", type=int, help="solo le ultime N giornate")
    s.add_argument("--tutte", action="store_true",
                   help="anche le chiamate interne e le sessioni temporanee")
    s.set_defaults(func=cmd_sessioni)

    s = sub.add_parser("lavagna", help="tutti i task aperti, di tutti gli agenti")
    s.add_argument("--stato", default="aperti")
    s.add_argument("--fonte", choices=["plancia", "claude", "codex"])
    s.set_defaults(func=cmd_lavagna)

    s = sub.add_parser("manda", help="manda un lavoro a un agente")
    s.add_argument("titolo", nargs="+")
    s.add_argument("--progetto")
    s.add_argument("--istruzioni", help="come lo vuoi fatto")
    s.add_argument("--agente", choices=["claude", "codex"], default="claude")
    s.add_argument("--modo", choices=["proposta", "esegui"], default="proposta")
    s.add_argument("--task", type=int, help="id del task di Plancia da chiudere")
    s.add_argument("--attendi", action="store_true",
                   help="accettato per compatibilita': il comando aspetta sempre la fine del lavoro")
    s.set_defaults(func=cmd_manda)

    s = sub.add_parser("riprendi", help="riprende un task nei suoi tre stati "
                                        "(viva/chiusa/persa), o attribuisce sessioni vecchie")
    s.add_argument("id", nargs="?", type=int, help="id del task di Plancia")
    s.add_argument("--dove", action="store_true", help="mostra anche la cartella")
    s.add_argument("--apri", action="store_true",
                   help="lancia la ripresa in un Terminale visibile")
    s.add_argument("--background", action="store_true",
                   help="lavoro senza testa NELLA sessione del task (chiusa: la stessa; "
                        "aperta: non parte niente; persa: una nuova, detto prima). "
                        "Resta in attesa del risultato: un lancio muore col comando che lo ha avviato")
    s.add_argument("--scrive", action="store_true",
                   help="con --background, puo' modificare i file del progetto")
    s.add_argument("--copia", action="store_true",
                   help="con --background, una COPIA della sessione (id nuovo) invece "
                        "della sessione stessa; e' l'unico modo di proseguire una sessione aperta")
    s.add_argument("--istruzioni", help="con --background, come lo vuoi fatto")
    s.add_argument("--backfill", action="store_true",
                   help="attribuisce una sessione ai task che non ne hanno una")
    s.add_argument("--secco", action="store_true",
                   help="con --backfill, conta senza scrivere niente")
    s.add_argument("--annulla", help="nome del batch di --backfill da disfare")
    s.set_defaults(func=cmd_riprendi)

    s = sub.add_parser("lanci", help="i lavori mandati agli agenti")
    s.add_argument("id", nargs="?", type=int)
    s.set_defaults(func=cmd_lanci)

    s = sub.add_parser("eventi", help="il registro degli eventi")
    s.add_argument("--dopo")
    s.add_argument("--tipo")
    s.add_argument("--limite", type=int, default=30)
    s.set_defaults(func=cmd_eventi)

    # `cerca` è l'alias italiano, come il resto dei comandi; `search` resta
    # perché sta negli script e negli alias già scritti.
    for nome in ("cerca", "search"):
        s = sub.add_parser(nome, help="cerca in quello che è stato detto")
        s.add_argument("query", nargs="+")
        s.add_argument("--limit", type=int, default=10)
        s.add_argument("--project", help="restringe a un progetto")
        s.set_defaults(func=cmd_search)

    s = sub.add_parser("ricorda", help="cosa richiamerebbe la memoria su questa frase")
    s.add_argument("testo", nargs="+")
    s.add_argument("--tutto", action="store_true",
                   help="mostra anche quello che resta sotto la soglia")
    s.add_argument("--progetti", action="store_true",
                   help="include anche le memorie di progetto, di solito escluse")
    s.set_defaults(func=cmd_ricorda)

    s = sub.add_parser("esporta", help="il cervello in un file solo, per il telefono")
    s.add_argument("--dove", help="dove scriverlo (predefinito ~/.plancia/memoria.html)")
    s.add_argument("--apri", action="store_true", help="mostra il file: nel Finder su macOS, aperto con il programma predefinito su Windows e Linux")
    s.set_defaults(func=cmd_esporta)

    s = sub.add_parser("init", help="costruisce la mappa dei progetti dai tuoi dati")
    s.add_argument("--force", action="store_true", help="riscrive il seed esistente")
    s.add_argument("--no-sync", action="store_true")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("install", help="collega MCP, hook, skill e comando")
    s.set_defaults(func=cmd_install)

    s = sub.add_parser("uninstall", help="scollega tutto (i dati restano)")
    s.set_defaults(func=cmd_uninstall)

    s = sub.add_parser("autostart", help="avvia la dashboard a ogni accesso")
    s.add_argument("stato", choices=["on", "off"])
    s.set_defaults(func=cmd_autostart)

    s = sub.add_parser("daily", help="riepilogo automatico ogni giorno")
    s.add_argument("stato", choices=["on", "off"])
    s.add_argument("ora", nargs="?", default="08:45", help="HH:MM, default 08:45")
    s.add_argument("--voce", action="store_true", help="leggilo anche ad alta voce")
    s.set_defaults(func=cmd_daily)

    s = sub.add_parser("flusso", help="da dove arrivano i dati e quanto sono freschi")
    s.set_defaults(func=cmd_flusso)

    s = sub.add_parser("esclusi", help="cartelle e sessioni private: elenco e pulizia")
    s.add_argument("--prova", action="store_true", help="conta senza toccare l'archivio")
    s.set_defaults(func=cmd_esclusi)

    s = sub.add_parser("guardiano", help="il guardiano dei compartimenti: stato e registro")
    s.add_argument("--registro", nargs="?", const=20, type=int, metavar="N",
                   help="le ultime N decisioni non ammesse (default 20)")
    s.add_argument("--stato", action="store_true",
                   help="modalita', compartimenti e righe recenti (il default)")
    s.set_defaults(func=cmd_guardiano)

    s = sub.add_parser("doctor", help="controlla lo stato")
    s.set_defaults(func=cmd_doctor)

    s = sub.add_parser("open", help="apre la dashboard nel browser")
    s.set_defaults(func=cmd_open)

    s = sub.add_parser("config", help="legge o scrive la configurazione")
    s.add_argument("chiave", nargs="?")
    s.add_argument("valore", nargs="?")
    s.set_defaults(func=cmd_config)

    return p


def main(argv=None):
    from . import piattaforma
    piattaforma.uscita_utf8()
    parser = build_parser()
    args, resto = parser.parse_known_args(argv)
    # `plancia pagina scrivi --tipo X titolo=...`: fino a Python 3.11 argparse non rimette
    # insieme le parole prima e dopo un'opzione, e quelle dopo le lascia qui
    if resto and getattr(args, "func", None) is cmd_pagina and not any(x.startswith("-") for x in resto):
        args.cosa = list(args.cosa or []) + resto
    elif resto:
        parser.error("unrecognized arguments: " + " ".join(resto))
    config.ensure_dirs()
    try:
        return args.func(args) or 0
    except config.ConfigIlleggibile as exc:
        print(f"config: {exc}: non scrivo niente, riparalo a mano", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
