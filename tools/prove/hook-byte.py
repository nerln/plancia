"""Quanto scrivono gli hook di Plancia nel contesto di una sessione.

Tutto quello che un hook scrive su stdout entra nel contesto e si paga in token.
Tetti (plancia/misura_hook.py): 0 byte sulla consegna di un subagente, al massimo
1.500 su un prompt umano (il richiamo delle memorie), al massimo 2.000 su SessionStart
(il briefing). Queste prove falliscono sopra.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent.parent

CONSEGNA = ("Another Claude session sent a message:\n<agent-message from=\"a1\">\n"
            "[Subagent hand-back] The text below is the final report of a subagent.\n"
            "  Ho finito.\n</agent-message>")


def _memoria(n, lunga=False):
    corpo = ("Una memoria lunga che racconta una decisione presa con i suoi perche', "
             "con nomi di file e comandi e date, ") * (6 if lunga else 1)
    return {"nome": f"memoria-{n}", "tipo": "feedback", "scope": "progetto-{n}",
            "descrizione": "una riga che dice di cosa parla questa memoria, " * (3 if lunga else 1),
            "corpo": corpo}


def esegui(prova):
    from plancia import briefing, misura_hook, richiamo

    # ---- turni che non ha scritto una persona
    non_umani = [
        CONSEGNA,
        "<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>",
        "<cross-session-message from=\"local_1\">Aggiornamento</cross-session-message>",
        "Stop hook feedback:\n[porta a termine il lavoro]",
        "Goal check-in: «porta a termine il lavoro» is still active",
        "A session-scoped Stop hook is now active with condition: ...",
        "[SYSTEM NOTIFICATION - NOT USER INPUT] qualcosa",
    ]
    prova("richiamo: riconosce i turni che non ha scritto una persona (consegne, notifiche, "
          "messaggi di altre sessioni, hook di stop, goal)",
          all(richiamo.turno_non_umano(p) for p in non_umani),
          str([p[:30] for p in non_umani if not richiamo.turno_non_umano(p)]))
    umani = ["a che punto sono con il progetto di ieri?",
             "[Image: original 2560x1640] guarda questa schermata",
             "riprendi il lavoro sulla notifica di stop del server"]
    prova("richiamo: ...e lascia passare quelli scritti da una persona",
          not any(richiamo.turno_non_umano(p) for p in umani))
    prova("richiamo: se lo stdin dicesse l'origine (origin.kind), vale quella",
          richiamo.turno_non_umano("ciao, tutto bene?", {"origin": {"kind": "task-notification"}})
          and not richiamo.turno_non_umano("ciao, tutto bene?", {"origin": {"kind": "human"}}))

    # ---- 0 byte sulla consegna di un subagente, senza nemmeno cercare
    chiamate = []

    def cerca_finta(*a, **k):
        chiamate.append(a)
        return [_memoria(1), _memoria(2)]

    uscita = richiamo.per_hook({"prompt": CONSEGNA, "session_id": "s"}, cerca_fn=cerca_finta)
    prova("richiamo: 0 byte sulla consegna di un subagente, e la ricerca non parte",
          uscita == "" and not chiamate, repr(uscita[:80]))

    # ---- al massimo 1.500 byte su un prompt umano, anche con memorie lunghe
    def cerca_lunghe(*a, **k):
        return [_memoria(i, lunga=True) for i in range(3)]

    uscita = richiamo.per_hook({"prompt": "a che punto sono con il progetto di ieri?",
                                "session_id": "s"}, cerca_fn=cerca_lunghe)
    n = len(uscita.encode("utf-8"))
    prova("richiamo: con tre memorie lunghe l'uscita intera (JSON) sta sotto 1.500 byte",
          0 < n <= misura_hook.TETTI["prompt umano"] and n <= richiamo.TETTO_BYTE_PROMPT,
          f"{n} byte")
    dentro = json.loads(uscita)["hookSpecificOutput"]["additionalContext"] if uscita else ""
    prova("richiamo: ...e quello che resta e' la memoria piu' pertinente, non un pezzo a caso",
          "memoria-0" in dentro and "memoria-2" not in dentro, dentro[:120])
    corta = richiamo.per_hook({"prompt": "a che punto sono con il progetto di ieri?"},
                              cerca_fn=lambda *a, **k: [_memoria(1)])
    prova("richiamo: una memoria corta passa intera",
          "memoria-1" in corta and "…" not in json.loads(corta)["hookSpecificOutput"]["additionalContext"])

    # ---- al massimo 2.000 byte su SessionStart, e la coda resta
    lungo = "\n".join(f"- progetto {i}: la prossima azione e' scritta qui per esteso, " * 2
                      for i in range(120))
    coda = "\n\nSessione ancorata al progetto `prova` (/tmp/prova)."
    uscita = briefing.uscita_sessione(lungo, coda)
    n = len(uscita.encode("utf-8"))
    prova("SessionStart: con un briefing di 20 KB l'uscita intera sta sotto 2.000 byte",
          0 < n <= misura_hook.TETTI["SessionStart"], f"{n} byte")
    prova("SessionStart: ...e la riga di ancoraggio della sessione c'e' ancora, intera",
          coda.strip() in json.loads(uscita)["hookSpecificOutput"]["additionalContext"])
    breve = briefing.uscita_sessione("Prossimi:\n- uno", "")
    prova("SessionStart: un briefing corto passa com'e'",
          json.loads(breve)["hookSpecificOutput"]["additionalContext"] == "Prossimi:\n- uno")

    # ---- gli script veri, su un archivio vuoto: la consegna non scrive niente
    casa = Path(tempfile.mkdtemp(prefix="plancia-prova-hook-byte-"))
    env = dict(os.environ, PLANCIA_HOME=str(casa / ".plancia"))
    r = subprocess.run([sys.executable, str(RADICE / "bin" / "plancia-richiamo")],
                       input=json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": CONSEGNA,
                                         "session_id": "s", "cwd": str(casa)}).encode("utf-8"),
                       capture_output=True, env=env, timeout=60)
    prova("bin/plancia-richiamo: sulla consegna di un subagente 0 byte su stdout",
          r.returncode == 0 and r.stdout == b"", repr(r.stdout[:80]))
    (casa / ".plancia").mkdir(parents=True, exist_ok=True)
    (casa / ".plancia" / "briefing.md").write_text(lungo, "utf-8")
    r = subprocess.run([sys.executable, str(RADICE / "bin" / "plancia-hook"), "--prova"],
                       input=json.dumps({"hook_event_name": "SessionStart", "session_id": "s",
                                         "cwd": str(casa)}).encode("utf-8"),
                       capture_output=True, env=env, timeout=60)
    prova("bin/plancia-hook: con un briefing.md di 20 KB, SessionStart scrive al massimo 2.000 byte",
          r.returncode == 0 and 0 < len(r.stdout) <= misura_hook.TETTI["SessionStart"],
          f"{len(r.stdout)} byte")

    # ---- il comando di misura
    settings = casa / "settings.json"
    settings.write_text(json.dumps({"hooks": {
        "SessionStart": [{"hooks": [{"type": "command", "command": "/x/bin/plancia-hook"},
                                    {"type": "command", "command": "/x/altro-strumento hook"}]}],
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "/x/bin/plancia-richiamo"}]}],
    }}), "utf-8")
    lanciati = []

    def lancia_finto(comando, payload):
        lanciati.append((comando, payload.get("prompt", "")[:20]))
        return 1800 if "plancia-hook" in comando else (0 if "hand-back" in payload.get("prompt", "") else 900)

    righe = misura_hook.misura(cwd=str(casa), settings=settings, lancia=lancia_finto)
    t = misura_hook.totali(righe)
    prova("misura-hook: conta i byte di Plancia sui tre eventi, e non lancia gli hook di altri",
          t == {"SessionStart": 1800, "prompt umano": 900, "consegna di un subagente": 0}
          and not any("altro-strumento" in c for c, _ in lanciati)
          and any(r["comando"].startswith("/x/altro-strumento") and not r["nostro"] for r in righe),
          str(t))
    prova("misura-hook: il testo dice evento, byte e tetto, e segna TROPPO sopra il tetto",
          "SessionStart: 1800 byte (tetto 2000) ok" in misura_hook.testo(righe)
          and "TROPPO" in misura_hook.testo([dict(righe[0], byte=2500)]))
