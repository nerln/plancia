"""Il lavoro di una sessione Claude aperta le arriva come messaggio (plancia/riprendi.py,
modo "consegna"), attraverso un `claude -p` minimo con il solo SendMessage. Nessun
`claude` vero: uno finto registra argomenti e testo."""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _finti import crea_finto  # noqa: E402


def _finto(cartella, risposta):
    return crea_finto(cartella / "bin", "claude", f"""
import sys
from pathlib import Path
casa = Path({str(cartella)!r})
(casa / "argv.txt").write_text("\\n".join(sys.argv[1:]), "utf-8")
(casa / "stdin.txt").write_bytes(sys.stdin.buffer.read())
sys.stdout.write({risposta!r})
""")


def esegui(prova):
    from plancia import cantiere, config, recap, riprendi

    casa = Path(tempfile.mkdtemp(prefix="plancia-prova-consegna-"))
    sessioni = casa / "claude" / "sessions"
    sessioni.mkdir(parents=True)
    sock = casa / "sock"
    sock.write_text("")
    sid = "aaaaaaaa-0000-4000-8000-000000000001"
    (sessioni / f"{os.getpid()}.json").write_text(json.dumps(
        {"pid": os.getpid(), "sessionId": sid, "messagingSocketPath": str(sock), "name": "prova"}))
    task = {"id": 7, "title": "chiudere la prova", "session_id": sid, "cwd": str(casa),
            "agent": "claude"}

    vecchi = (config.CLAUDE_DIR, recap.claude_bin, cantiere.avvia)
    avviati = []
    try:
        config.CLAUDE_DIR = casa / "claude"
        cantiere.avvia = lambda *a, **k: avviati.append(k) or {"run": 1}

        prova("consegna: con la sessione Claude aperta e il suo socket si trova l'indirizzo esatto",
              riprendi._socket_vivo(sid) == str(sock) and riprendi._socket_vivo("altra") is None)
        p = riprendi.lancia(None, "t", task=task, anteprima=True)["piano"]
        prova("consegna: il piano lo dice PRIMA di partire (modo consegna, stessa conversazione)",
              p["modo"] == "consegna" and p["sessione"] == sid and "messaggio" in p["avviso"],
              str(p)[:200])

        recap.claude_bin = lambda: _finto(casa, "fatto")
        e = riprendi.lancia(None, "t", task=task)
        argv = (casa / "argv.txt").read_text("utf-8").splitlines()
        testo = (casa / "stdin.txt").read_text("utf-8")
        prova("consegna: riuscita, e non parte nessun agente nuovo ne' un --resume",
              e.get("consegnato") is True and e.get("continua") == "consegna" and not avviati,
              str(e)[:200])
        prova("consegna: il messaggero e' minimo (Haiku, niente impostazioni ne' MCP, solo SendMessage)",
              "--allowedTools=SendMessage" in argv and "--strict-mcp-config" in argv
              and argv[argv.index("--setting-sources") + 1] == "" and "haiku" in argv
              and "--resume" not in argv, str(argv))
        prova("consegna: all'indirizzo esatto della sessione, con il testo del task intero",
              f"uds:{sock}" in testo and "riprendi il task 7 di Plancia: chiudere la prova" in testo,
              testo[:200])

        recap.claude_bin = lambda: _finto(casa, "SendMessage failed: not reachable")
        e = riprendi.lancia(None, "t", task=task)
        prova("consegna fallita: lo dice, e lascia il messaggio da incollare (nessun ripiego che apre)",
              e.get("consegnato") is False and e.get("lanciato") is False
              and "not reachable" in e.get("motivo", "")
              and e.get("messaggio", "").startswith("riprendi il task 7") and not avviati,
              str(e)[:200])

        # il registro dice il pid col nome del file: una voce rimasta di un processo morto
        (sessioni / f"{os.getpid()}.json").unlink()
        (sessioni / "999999.json").write_text(json.dumps(
            {"pid": 999999, "sessionId": sid, "messagingSocketPath": str(sock)}))
        prova("consegna: processo morto, niente indirizzo", riprendi._socket_vivo(sid) is None)

        vecchio_stato = riprendi._stato_da
        riprendi._stato_da = lambda *a, **k: {"stato": "viva", "motivo": "rollout recente",
                                             "agent": "codex", "cwd": str(casa)}
        try:
            p = riprendi.piano(None, "codex", sid, str(casa))
        finally:
            riprendi._stato_da = vecchio_stato
        prova("Codex aperto: nessuna consegna (non c'e' un modo supportato), il messaggio da incollare",
              p["modo"] == "niente", str(p)[:160])
    finally:
        config.CLAUDE_DIR, recap.claude_bin, cantiere.avvia = vecchi
