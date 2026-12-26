"""Quanti byte scrivono gli hook di Plancia nel contesto di una sessione.

Tutto quello che un hook scrive su stdout entra nel contesto: lo si paga in token a
ogni sessione o a ogni turno. `plancia misura-hook` lancia gli hook installati in
`settings.json` su tre eventi e conta i byte:

    SessionStart                 l'apertura di una sessione       tetto 2.000
    prompt umano                 un messaggio scritto da te        tetto 1.500
    consegna di un subagente     un turno che non scrive nessuno   tetto 0

Si lanciano solo gli hook di Plancia (plancia-hook, plancia-richiamo), con `--prova`:
niente in coda, niente segnato come gia' detto. Quelli di altri strumenti si
elencano ma non si eseguono: lanciarli con un evento finto potrebbe avere effetti
(segnare messaggi come letti, scrivere un registro) che qui non si controllano.
"""

import json
import subprocess
from pathlib import Path

from . import config

TETTI = {"SessionStart": 2000, "prompt umano": 1500, "consegna di un subagente": 0}

_NOSTRI = ("plancia-hook", "plancia-richiamo")

_PROMPT_UMANO = ("a che punto sono con il progetto su cui lavoravo ieri? "
                 "riprendiamo da dove l'avevamo lasciato")
_CONSEGNA = ("Another Claude session sent a message:\n<agent-message from=\"a1b2\">\n"
             "[Subagent hand-back] The text below is the final report of a subagent.\n"
             "  Ho finito: commit abc1234, prove verdi.\n</agent-message>")


def eventi(cwd: str):
    """I tre eventi: (nome, evento di Claude Code, payload)."""
    base = {"session_id": "misura-hook-00000000", "cwd": cwd,
            "transcript_path": "", "permission_mode": "default"}
    return [
        ("SessionStart", "SessionStart",
         dict(base, hook_event_name="SessionStart", source="startup")),
        ("prompt umano", "UserPromptSubmit",
         dict(base, hook_event_name="UserPromptSubmit", prompt=_PROMPT_UMANO)),
        ("consegna di un subagente", "UserPromptSubmit",
         dict(base, hook_event_name="UserPromptSubmit", prompt=_CONSEGNA)),
    ]


def installati(settings=None) -> dict:
    """{evento: [comando, ...]} dagli hook di `settings.json`."""
    percorso = Path(settings) if settings else config.CLAUDE_SETTINGS
    try:
        dati = json.loads(percorso.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    fuori = {}
    for evento, gruppi in (dati.get("hooks") or {}).items():
        for g in gruppi or []:
            for h in (g or {}).get("hooks") or []:
                if h.get("type", "command") == "command" and h.get("command"):
                    fuori.setdefault(evento, []).append(h["command"])
    return fuori


def _nostro(comando: str) -> bool:
    return any(n in comando for n in _NOSTRI)


def _lancia(comando: str, payload: dict, timeout: float = 30) -> int:
    """I byte che il comando scrive su stdout con questo payload. Lo si lancia come lo
    lancia Claude Code, attraverso la shell, con `--prova` in fondo."""
    from . import piattaforma
    r = subprocess.run(comando + " --prova", shell=True,
                       input=json.dumps(payload).encode("utf-8"),
                       capture_output=True, timeout=timeout, **piattaforma.opzioni_figlio())
    return len(r.stdout)


def misura(cwd: str = None, settings=None, lancia=None) -> list:
    """Una riga per (evento, hook): {evento, comando, byte (None se non lanciato),
    nostro}."""
    cwd = cwd or str(Path.cwd())
    lancia = lancia or _lancia
    hook = installati(settings)
    righe = []
    for nome, evento, payload in eventi(cwd):
        for comando in hook.get(evento, []):
            if _nostro(comando):
                try:
                    n = lancia(comando, payload)
                except Exception:
                    n = None
                righe.append({"evento": nome, "comando": comando, "byte": n, "nostro": True})
            else:
                righe.append({"evento": nome, "comando": comando, "byte": None, "nostro": False})
    return righe


def totali(righe: list) -> dict:
    """{evento: byte degli hook di Plancia} per i tre eventi."""
    t = {n: 0 for n in TETTI}
    for r in righe:
        if r["nostro"] and r["byte"]:
            t[r["evento"]] += r["byte"]
    return t


def testo(righe: list) -> str:
    t = totali(righe)
    out = []
    for nome, tetto in TETTI.items():
        stato = "ok" if t[nome] <= tetto else "TROPPO"
        out.append(f"{nome}: {t[nome]} byte (tetto {tetto}) {stato}")
        for r in righe:
            if r["evento"] != nome:
                continue
            if r["nostro"]:
                b = "non partito" if r["byte"] is None else f"{r['byte']} byte"
                out.append(f"    {b:>12}  {r['comando']}")
            else:
                out.append(f"    {'non lanciato':>12}  {r['comando']}  (non di Plancia)")
    return "\n".join(out)
