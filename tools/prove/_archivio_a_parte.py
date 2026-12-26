"""Materiale di supporto: un modulo di prova che gira in un processo suo, con un archivio,
una casa, un Claude Code e dei comandi finti tutti suoi. Non e' una prova.

    def dentro(prova): ...            # le prove, in un processo con l'ambiente finto
    def esegui(prova): _archivio_a_parte.lancia(__file__, prova)
    if __name__ == "__main__": _archivio_a_parte.dentro_al_processo(dentro)

Serve a chi prova cose che scrivono fuori dal database (gli hook, le caselle di posta) o
che contano le chiamate a `claude`: cambiare le costanti di `config` nel processo di
tools/prova.py lascerebbe tracce alle prove dopo.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent.parent

#: Il `claude` finto: segna argomenti e stdin, e risponde come `--output-format json`.
CLAUDE = r'''
import json, os, sys
chiesto = sys.stdin.read() if not sys.stdin.isatty() else ""
with open(os.environ["PROVA_CHIAMATE"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "stdin": chiesto}) + "\n")
if os.environ.get("PROVA_CLAUDE_ROTTO"):
    print(json.dumps({"is_error": True, "result": "Failed to authenticate"})); sys.exit(1)
print(json.dumps({"is_error": False, "total_cost_usd": 0.0123, "usage": {"input_tokens": 100,
  "cache_creation_input_tokens": 20, "cache_read_input_tokens": 3, "output_tokens": 45},
  "result": "```json\n" + json.dumps({"cosa": "Chiudere la prova", "perche": "Scade domani.",
                                      "riassunto": "Una giornata piena."}) + "\n```"}))
'''


def lancia(modulo, prova, timeout=240) -> None:
    sys.path.insert(0, str(QUI))
    import _finti
    base = Path(tempfile.mkdtemp(prefix="plancia-a-parte-"))
    for d in ("casa", "dati", "claude/sessions", "codex", "bin"):
        (base / d).mkdir(parents=True)
    inerte = "import sys\nsys.exit(1)\n"
    for nome in ("launchctl", "osascript", "schtasks", "systemctl", "crontab", "codex", "say",
                 "afplay", "gh", "posta"):
        _finti.crea_finto(base / "bin", nome, inerte)
    _finti.crea_finto(base / "bin", "claude", CLAUDE)
    env = dict(os.environ)
    _finti.casa_finta(env, base / "casa")
    env.update(PATH=_finti.path_con(base / "bin"), PLANCIA_HOME=str(base / "dati"),
               CLAUDE_CONFIG_DIR=str(base / "claude"), CODEX_HOME=str(base / "codex"),
               PROVA_CHIAMATE=str(base / "chiamate.jsonl"), PROVA_BASE=str(base))
    for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID"):
        env.pop(k, None)
    r = subprocess.run([sys.executable, str(modulo)], env=env, capture_output=True, cwd=str(base),
                       encoding="utf-8", errors="replace", timeout=timeout)
    viste = 0
    for riga in r.stdout.splitlines():
        if riga.startswith("@@"):
            nome, ok, dettaglio = json.loads(riga[2:])
            prova(nome, ok, dettaglio)
            viste += 1
    prova(f"{Path(modulo).stem}: il processo a parte arriva in fondo", r.returncode == 0 and viste > 0,
          (r.stderr or r.stdout)[-700:])


def dentro_al_processo(dentro) -> None:
    sys.path.insert(0, str(RADICE))

    def prova(nome, ok, dettaglio=""):
        print("@@" + json.dumps([nome, bool(ok), str(dettaglio)[:600]]), flush=True)
    dentro(prova)


def chiamate() -> list:
    """Le chiamate al `claude` finto fatte finora."""
    try:
        righe = Path(os.environ["PROVA_CHIAMATE"]).read_text("utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(r) for r in righe]


def configura(**chiavi) -> None:
    f = Path(os.environ["PLANCIA_HOME"]) / "config.json"
    cfg = json.loads(f.read_text("utf-8")) if f.exists() else {"code_roots": [], "gh_enabled": False}
    cfg.update(chiavi)
    f.write_text(json.dumps(cfg), "utf-8")
