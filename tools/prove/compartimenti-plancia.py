"""Prove per E1-PLANCIA: Plancia mostra a ogni sessione solo il suo compartimento.

Tutto in un ambiente isolato, come tools/prove/esclusi.py e guardiano.py:
PLANCIA_HOME, CLAUDE_CONFIG_DIR e HOME sono cartelle temporanee (mai ~/.plancia,
~/.claude o la home vera), e il PATH mette per primi strumenti finti e inerti
(launchctl, osascript, schtasks, systemctl, crontab, claude, codex: escono 1 e
non fanno niente, `claude` in piu' lascia un segnale se qualcuno lo lancia).
Ogni parte di Plancia si prova COME LA USA CHI LA USA: l'hook `bin/plancia-hook`
(SessionStart) e `bin/plancia-richiamo` (UserPromptSubmit) come sottoprocessi con
il JSON su stdin, il server MCP `bin/plancia-mcp` lanciato con la cwd dentro un
compartimento e `CLAUDE_CODE_SESSION_ID` finto, la dashboard `plancia serve` su
una porta libera. Niente si importa da `plancia.compartimenti_viste`: la prova
deve poter girare (e fallire) sul commit di base, dove quel modulo non c'e'. Tutti
i sottoprocessi girano con `/usr/bin/python3` (3.9) quando c'e': e' anche la
prova che il codice nuovo regge la versione piu' vecchia.

I compartimenti sono finti: `alfa` e `beta` (nominati, con una cartella ciascuno) e
il predefinito, che non ha cartelle. Ogni oggetto porta nel nome una parola
marcatore (QUERCIA per alfa, SALICE per beta, FAGGIO per il predefinito) cosi'
"non contiene niente dell'altro" e' un confronto su testo, sul corpo intero di
ogni risposta e non su un campo scelto.

Le parti:

- senza config e con la sola voce `predefinito`: tutto come prima (hook,
  richiamo, MCP, dashboard vedono tutto) e `/api/compartimenti` dice che non c'e'
  niente da scegliere;
- briefing (SessionStart): la sessione di alfa vede solo alfa, quella del
  predefinito solo il predefinito, e l'avviso di una sessione aperta in una
  cartella contenitore non elenca i progetti degli altri (prova 4 della
  specifica);
- richiamo (UserPromptSubmit): il caso vero del 29/09, cioe' la memoria
  automatica di un nominato (`<claude>/projects/<codifica della sua cartella>/
  memory/`) richiamata da una sessione del predefinito, e il contrario;
- MCP: ricerca, progetti, task, post, sessioni, memoria, eventi, lavagna,
  briefing filtrati nei due sensi; scritture incrociate rifiutate con un messaggio
  chiaro (`plancia_task_add`, `plancia_project_update`, `plancia_task_update`,
  `plancia_post_update`, `plancia_log`, `plancia_manda`); una sessione che ha
  segnali di due nominati non vede niente;
- dashboard: con `?compartimento=alfa` ogni rotta di lettura torna solo alfa,
  senza parametro il predefinito, un nome sconosciuto e' un errore, un task nato
  nella vista di alfa e' di alfa;
- config rotta: si usa l'ultima copia valida;
- il filtro su un archivio grande, con il tempo che costa.

Su Windows i compartimenti sono spenti (`piattaforma.compartimenti_supportati`: ragionano
su percorsi POSIX). Gira davvero solo la parte "senza compartimenti" (e "con la sola voce
`predefinito`"): l'hook, il richiamo, l'MCP e la dashboard vedono tutto. Tutto il resto si
segna "saltato: non supportato su Windows" controllo per controllo, con lo stesso totale
di macOS e Linux (vedi `_saltati.py`). Le prove del comportamento su Windows sono in
`windows-hook.py`.
"""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent.parent


def _carica_finti():
    """`_finti.py` (materiale di supporto, non una prova) sta accanto a questo file."""
    if "_finti" not in sys.modules:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_finti", Path(__file__).resolve().parent / "_finti.py")
        modulo = importlib.util.module_from_spec(spec)
        sys.modules["_finti"] = modulo
        spec.loader.exec_module(modulo)
    return sys.modules["_finti"]


_finti = _carica_finti()


def _carica_saltati():
    """`_saltati.py` (materiale di supporto, non una prova) sta accanto a questo file."""
    if "_saltati" not in sys.modules:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_saltati", Path(__file__).resolve().parent / "_saltati.py")
        modulo = importlib.util.module_from_spec(spec)
        sys.modules["_saltati"] = modulo
        spec.loader.exec_module(modulo)
    return sys.modules["_saltati"]


_saltati = _carica_saltati()
PYTHON = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable

MARCHI = {"alfa": "QUERCIA", "beta": "SALICE", "predefinito": "FAGGIO"}
PAROLA_ALFA_1 = "zafferano mongolfiera"      # memoria di alfa, specchio della radice
PAROLA_ALFA_2 = "peperoncino tamarindo"      # memoria di alfa, specchio di una discendente
PAROLA_PRED = "cardamomo lampone"            # memoria del predefinito
PAROLA_ALFA_3 = "rabarbaro genziana"         # memoria di alfa con uno `scope` che non dice niente


def _codifica(p) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(str(p)))


# --------------------------------------------------------------------------
# ambiente isolato
# --------------------------------------------------------------------------

#: Il `claude` finto: segna gli argomenti e il prompt ed esce 1. Come `claude -p` vero, se fra
#: gli argomenti non c'e' un prompt, il prompt e' lo stdin (su Windows Plancia lo passa cosi':
#: un `claude.cmd` di npm taglia un argomento alla prima riga a capo). Lo stdin si legge solo
#: quando la riga di comando finisce con un'opzione o con il valore di una opzione, e mai
#: per piu' di 5 secondi. Anche quando ci sono `--allowedTools` o `--disallowedTools`
#: (liste che si mangiano qualunque argomento dopo: Jarvis passa il prompt dallo stdin,
#: 22-SERVER) e non c'e' un processo caldo a flusso (`--input-format`). Gli altri chiamanti (il filo del cantiere, Jarvis) hanno un
#: prompt-argomento o uno stdin che chiudono da soli, e restano come prima.
_FINTO_CLAUDE = (
    "import sys, threading\n"
    "args = sys.argv[1:]\n"
    "con_valore = ('--model', '--output-format', '--input-format', '--resume',\n"
    "              '--permission-mode', '--append-system-prompt')\n"
    "senza_prompt = (not args or args[-1].startswith('-')\n"
    "                or (len(args) > 1 and args[-2] in con_valore)\n"
    "                or (('--disallowedTools' in args or '--allowedTools' in args)\n"
    "                    and '--input-format' not in args))\n"
    "letto = []\n"
    "if '-p' in args and senza_prompt and not sys.stdin.isatty():\n"
    "    try:\n"
    "        sys.stdin.reconfigure(encoding='utf-8', errors='replace')\n"
    "    except Exception:\n"
    "        pass\n"
    "    t = threading.Thread(target=lambda: letto.append(sys.stdin.read()), daemon=True)\n"
    "    t.start()\n"
    "    t.join(5)\n"
    "riga = ' '.join(sys.argv) + (' [stdin] ' + ''.join(letto) if letto else '')\n"
    "open(%r, 'a', encoding='utf-8').write(riga + '\\n')\n"
    "sys.exit(1)\n")


def _ambiente(base: Path) -> dict:
    home = base / "home"
    bin_finto = base / "bin"
    segnale = base / "claude-chiamato"
    home.mkdir(parents=True, exist_ok=True)
    bin_finto.mkdir(parents=True, exist_ok=True)
    for nome in ("launchctl", "osascript", "schtasks", "systemctl", "crontab",
                 "claude", "codex"):
        # inerte: si segna la chiamata ed esce 1 (lo stesso programma su ogni sistema)
        _finti.crea_finto(bin_finto, nome,
                          "import sys\n"
                          f"open({str(segnale)!r}, 'a', encoding='utf-8')"
                          ".write(' '.join(sys.argv) + '\\n')\n"
                          "sys.exit(1)\n" if nome != "claude" else _FINTO_CLAUDE % str(segnale))
    env = dict(os.environ)
    _finti.casa_finta(env, home)
    env.update({
        "PATH": _finti.path_con(bin_finto),
        "PLANCIA_HOME": str(base / "dati"),
        "CLAUDE_CONFIG_DIR": str(base / "claude"),
        "CODEX_HOME": str(base / "codex"),
    })
    for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PID"):
        env.pop(k, None)
    (base / "dati").mkdir(parents=True, exist_ok=True)
    return env


def _scrivi_config(env: dict, extra: dict = None, comp=None) -> None:
    # il codice messo da parte si prova da acceso (di serie e' spento: jarvis-spento.py)
    cfg = {"jarvis": True, "motore_riepilogo": "template", "contenitori": [env["_CONTENITORE"]]
           if "_CONTENITORE" in env else []}
    if comp is not None:
        cfg["compartimenti"] = comp
    if extra:
        cfg.update(extra)
    Path(env["PLANCIA_HOME"], "config.json").write_text(json.dumps(cfg), "utf-8")


def _env_sub(env: dict) -> dict:
    """L'ambiente che si passa ai sottoprocessi (senza le chiavi interne)."""
    return {k: v for k, v in env.items() if not k.startswith("_")}


def _config_comp(w: Path, sessioni_beta=None) -> dict:
    return {
        "alfa": {"cartelle": [str(w / "alfa")]},
        "beta": {"cartelle": [str(w / "beta")], "sessioni": sessioni_beta or []},
        "predefinito": {},
    }


# --------------------------------------------------------------------------
# l'archivio finto
# --------------------------------------------------------------------------

_SCRIPT_FIXTURE = r'''
import json, os, sys
sys.path.insert(0, "__RADICE__")
from plancia import actions, store, turni
spec = json.loads(os.environ["FIX"])
conn = store.connect(); store.init_db(conn)
ts = "2026-09-20T09:00:00Z"

def prog(key, name, path, passo):
    pid = store.upsert_project(conn, key, name, next_action=passo, auto=0,
                               last_activity=ts, summary=name + " riassunto")
    store.link_project(conn, pid, "path", path)
    return pid

P = {}
for c, d in spec["progetti"].items():
    P[c] = prog(d["key"], d["nome"], d["path"], d["passo"])
# il progetto di alfa e' figlio di un'area del predefinito: chi guarda alfa non
# vede il padre, e il figlio deve restare nell'albero
conn.execute("UPDATE projects SET parent_id=? WHERE id=?", (P["predefinito"], P["alfa"]))
conn.commit()

def ses(sid, pid, cwd, file, title):
    conn.execute(
        "INSERT INTO sessions(session_id, project_id, file, cwd, title, first_prompt, "
        "started_at, ended_at, n_user, n_assistant, n_tools, agent) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,'claude')",
        (sid, pid, file, cwd, title, "primo prompt " + title, ts, ts, 3, 3, 1))
    store.add_event(conn, ts, "sessione", title, "3 messaggi", pid, sid, "claude",
                    dedup="sessione:" + sid)

for c, s in spec["sessioni"].items():
    ses(s["id"], P[c], s["cwd"], s["file"], s["titolo"])
conn.commit()

for t in spec["task"]:
    actions.task_add(conn, t["titolo"], "", t.get("progetto"), 2, None, "", "claude",
                     session_id=t.get("sessione"), cwd=t.get("cwd"))
for p in spec["post"]:
    actions.post_add(conn, p["testo"], "x", "bozza", p.get("progetto"))
for e in spec["eventi"]:
    actions.log_event(conn, e["titolo"], "nota", "", e.get("progetto"))
conn.commit()

for k in spec["memorie"]:
    conn.execute(
        "INSERT INTO knowledge(name, path, scope, description, type, body, links, "
        "project_id, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (k["nome"], k["path"], k["scope"], k["descrizione"], "feedback", k["corpo"],
         "[]", None, ts))
conn.commit()

# tasks fermi da giorni (alimentano le proposte), lanci falliti, la lavagna, i
# repository con modifiche, le skill: una vista vuota non proverebbe niente
for c, d in spec["extra"].items():
    conn.execute("UPDATE tasks SET status='in corso', updated_at=? WHERE title=?",
                 ("2026-09-0%d" % d["giorno"] + "T00:00:00Z", d["task_fermo"]))
    conn.execute(
        "INSERT INTO runs(agente, modo, prompt, cwd, stato, inizio, fine, esito) "
        "VALUES('claude','proposta',?,?,'fallito',?,?,?)",
        (d["marchio"] + " lancio fallito\nsecondo rigo", d["cwd"], store.now(), store.now(),
         "esito " + d["marchio"]))
    conn.execute(
        "INSERT INTO agenda(fonte, chiave, titolo, dettaglio, stato, stato_origine, agente, "
        "sessione, project_id, creato_at, aggiornato_at, visto_at) "
        "VALUES('claude', ?, ?, '', 'aperto', 'pending', 'claude', ?, ?, ?, ?, ?)",
        ("voce-" + c, "voce lavagna " + d["marchio"], d["sessione"], P[c], ts, ts, ts))
    conn.execute(
        "INSERT INTO repos(name, description, local_path, project_id, dirty, updated_at) "
        "VALUES(?,?,?,?,?,?)",
        ("repo-" + d["marchio"].lower(), "repo " + d["marchio"], d["cwd"], P[c], d["dirty"], ts))
    conn.execute(
        "INSERT INTO commits(repo, sha, message, date, session_id) VALUES(?,?,?,?,?)",
        ("repo-" + d["marchio"].lower(), "sha" + c, "commit " + d["marchio"], ts, d["sessione"]))
    store.add_event(conn, ts, "commit", "commit " + d["marchio"], "repo-" + d["marchio"].lower(),
                    P[c], "sha" + c, "github", dedup="commit:" + c)
    conn.execute(
        "INSERT INTO capabilities(name, kind, description, path, meta, updated_at, body) "
        "VALUES(?,?,?,?,?,?,?)",
        ("skill-" + d["marchio"].lower(), "skill", "skill " + d["marchio"],
         d["cwd"] + "/.claude/skills/x/SKILL.md", "{}", ts, "corpo " + d["marchio"]))
conn.commit()

turni.prepara(conn)
for t in spec["turni"]:
    conn.execute(
        "INSERT INTO turni_fts(testo, sessione, ruolo, ts, progetto, percorso, riga) "
        "VALUES(?,?,?,?,?,?,?)",
        (t["testo"], t["sessione"], "user", ts, "etichetta", t["percorso"], 1))
conn.commit()
store.rebuild_search(conn)
conn.commit()
print(json.dumps({"ok": True}))
'''


def _memoria(nome, argomento, marchio, cartella_specchio, claude: Path) -> dict:
    """Una memoria che il richiamo puo' trovare: descrizione + corpo oltre la
    soglia di sostanza (200 caratteri), l'argomento ripetuto. Sta nello
    specchio (`<claude>/projects/<codifica>/memory/`) della cartella data."""
    scope = _codifica(cartella_specchio)
    path = claude / "projects" / scope / "memory" / (nome + ".md")
    path.parent.mkdir(parents=True, exist_ok=True)
    corpo = ("%s: %s. Quando si parla di %s conviene ricordare che %s e' la "
             "regola di questo lavoro: %s, sempre %s, senza eccezioni, e "
             "%s va controllato ogni volta prima di andare avanti."
             % (marchio, argomento, argomento, argomento, argomento, argomento,
                argomento))
    path.write_text("---\nname: %s\n---\n%s\n" % (nome, corpo), "utf-8")
    return {"nome": nome, "path": str(path), "scope": scope,
            "descrizione": "%s nota su %s" % (marchio, argomento), "corpo": corpo}


def _prepara(base: Path) -> dict:
    """Le cartelle, le trascrizioni vuote, e lo `spec` per lo script della
    base di dati. Torna tutto quello che serve alle prove."""
    env = _ambiente(base)
    w = Path(os.path.realpath(base / "w"))
    claude = Path(os.path.realpath(base / "claude"))
    dirs = {"alfa": w / "alfa" / "quercia", "beta": w / "beta" / "salice",
            "predefinito": w / "pred" / "faggio"}
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    (w / "alfa" / "altra").mkdir(parents=True, exist_ok=True)
    env["_CONTENITORE"] = str(w)

    ids = {"alfa": "aaaaaaaa-0000-4000-8000-00000000000a",
           "beta": "bbbbbbbb-0000-4000-8000-00000000000b",
           "predefinito": "pppppppp-0000-4000-8000-00000000000c"}
    file = {}
    for c, d in dirs.items():
        f = claude / "projects" / _codifica(d) / (ids[c] + ".jsonl")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("", "utf-8")
        file[c] = str(f)

    spec = {
        "progetti": {
            "alfa": {"key": "quercia", "nome": "QUERCIA progetto", "path": str(dirs["alfa"]),
                     "passo": "passo QUERCIA"},
            "beta": {"key": "salice", "nome": "SALICE progetto", "path": str(dirs["beta"]),
                     "passo": "passo SALICE"},
            "predefinito": {"key": "faggio", "nome": "FAGGIO progetto",
                            "path": str(dirs["predefinito"]), "passo": "passo FAGGIO"},
        },
        "sessioni": {c: {"id": ids[c], "cwd": str(dirs[c]), "file": file[c],
                         "titolo": "sessione %s" % MARCHI[c]} for c in dirs},
        "task": [
            {"titolo": "task QUERCIA con progetto", "progetto": "quercia",
             "sessione": ids["alfa"], "cwd": str(dirs["alfa"])},
            # senza progetto: il compartimento lo dice solo la sessione
            {"titolo": "task QUERCIA solo sessione", "sessione": ids["alfa"]},
            # senza sessione e senza cwd: lo dice solo il progetto
            {"titolo": "task QUERCIA solo progetto", "progetto": "quercia"},
            {"titolo": "task FAGGIO con progetto", "progetto": "faggio",
             "sessione": ids["predefinito"], "cwd": str(dirs["predefinito"])},
            {"titolo": "task FAGGIO solo progetto", "progetto": "faggio"},
            {"titolo": "task FAGGIO libero"},
            {"titolo": "task SALICE con progetto", "progetto": "salice",
             "sessione": ids["beta"], "cwd": str(dirs["beta"])},
        ],
        "post": [{"testo": "post QUERCIA bozza", "progetto": "quercia"},
                 {"testo": "post FAGGIO bozza", "progetto": "faggio"},
                 {"testo": "post SALICE bozza", "progetto": "salice"}],
        "eventi": [{"titolo": "nota QUERCIA", "progetto": "quercia"},
                   {"titolo": "nota FAGGIO", "progetto": "faggio"},
                   {"titolo": "nota SALICE", "progetto": "salice"}],
        "memorie": [
            # il caso del 29/09: la memoria automatica di alfa sta nello specchio
            # della sua cartella, e non e' sotto nessuna sua `cartella`
            _memoria("quercia-ricetta", PAROLA_ALFA_1, "QUERCIA", w / "alfa", claude),
            _memoria("quercia-spezie", PAROLA_ALFA_2, "QUERCIA", w / "alfa" / "altra", claude),
            _memoria("faggio-dolci", PAROLA_PRED, "FAGGIO", dirs["predefinito"], claude),
        ],
        "extra": {
            "alfa": {"marchio": "QUERCIA", "task_fermo": "task QUERCIA con progetto",
                     "giorno": 1, "dirty": 9, "cwd": str(dirs["alfa"]), "sessione": ids["alfa"]},
            "predefinito": {"marchio": "FAGGIO", "task_fermo": "task FAGGIO con progetto",
                            "giorno": 2, "dirty": 5, "cwd": str(dirs["predefinito"]),
                            "sessione": ids["predefinito"]},
            "beta": {"marchio": "SALICE", "task_fermo": "task SALICE con progetto",
                     "giorno": 3, "dirty": 3, "cwd": str(dirs["beta"]), "sessione": ids["beta"]},
        },
        "turni": [
            {"testo": "QUERCIA parlava del ciliegio in fiore di primavera oggi",
             "sessione": ids["alfa"], "percorso": file["alfa"]},
            {"testo": "FAGGIO parlava del ciliegio in fiore di primavera oggi",
             "sessione": ids["predefinito"], "percorso": file["predefinito"]},
            {"testo": "SALICE parlava del ciliegio in fiore di primavera oggi",
             "sessione": ids["beta"], "percorso": file["beta"]},
        ],
    }
    # una memoria nello specchio di alfa ma con uno `scope` che non c'entra: il
    # percorso del file basta a dire di chi e'
    strana = _memoria("quercia-strana", PAROLA_ALFA_3, "QUERCIA", w / "alfa", claude)
    strana["scope"] = "scope-strano"
    spec["memorie"].append(strana)
    # memorie di riempimento del predefinito: rendono il bm25 del richiamo
    # realistico (un indice con tre righe non discrimina)
    riempi = ["rosmarino origano basilico", "mandorla nocciola pistacchio",
              "ginepro alloro salvia", "sedano carota cipolla", "melograno cachi fico",
              "zenzero curcuma cannella", "vaniglia cacao caffe", "aceto senape rafano",
              "lenticchie ceci fagioli", "orzo farro segale"]
    for i, arg in enumerate(riempi):
        spec["memorie"].append(_memoria("riempimento-%d" % i, arg, "FAGGIO",
                                        dirs["predefinito"], claude))
    r = subprocess.run([PYTHON, "-c", _SCRIPT_FIXTURE.replace("__RADICE__", str(RADICE))],
                       env=dict(_env_sub(env), FIX=json.dumps(spec)),
                       capture_output=True, text=True, timeout=180)
    return {"env": env, "w": w, "claude": claude, "dirs": dirs, "ids": ids, "file": file,
            "spec": spec, "fixture_ok": r.returncode == 0 and '"ok": true' in r.stdout,
            "fixture_err": (r.stderr or r.stdout)[-1500:]}


# --------------------------------------------------------------------------
# i sottoprocessi
# --------------------------------------------------------------------------

def _hook(fix, comp: str, cwd=None, evento="SessionStart") -> dict:
    """L'uscita di `bin/plancia-hook` per una sessione del compartimento
    `comp`: `{"testo": additionalContext o "", "uscita": stdout}`."""
    payload = {"hook_event_name": evento, "session_id": fix["ids"][comp],
               "transcript_path": fix["file"][comp],
               "cwd": str(cwd or fix["dirs"][comp]), "source": "startup"}
    return _hook_payload(fix, payload)


def _hook_payload(fix, payload) -> dict:
    p = subprocess.run([PYTHON, str(RADICE / "bin" / "plancia-hook")],
                       input=json.dumps(payload), capture_output=True, text=True,
                       encoding="utf-8", errors="replace",
                       env=_env_sub(fix["env"]), timeout=60)
    testo = ""
    try:
        testo = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    except Exception:  # noqa: BLE001
        pass
    return {"testo": testo, "uscita": p.stdout, "codice": p.returncode, "err": p.stderr}


def _richiamo(fix, comp: str, prompt: str, cwd=None) -> str:
    """Il testo che `bin/plancia-richiamo` porterebbe in contesto ("" se tace)."""
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": fix["ids"][comp] + "-r",
               "transcript_path": fix["file"][comp], "prompt": prompt,
               "cwd": str(cwd or fix["dirs"][comp])}
    # il session_id del richiamo deve essere quello della sessione (e' un segnale
    # di appartenenza): il file `richiamo-<id>.json` di "gia' detto" e' per id,
    # quindi si cancella fra una chiamata e l'altra
    payload["session_id"] = fix["ids"][comp]
    coda = Path(fix["env"]["PLANCIA_HOME"]) / "queue"
    if coda.is_dir():
        for f in coda.glob("richiamo-*.json"):
            f.unlink()
    p = subprocess.run([PYTHON, str(RADICE / "bin" / "plancia-richiamo")],
                       input=json.dumps(payload), capture_output=True, text=True,
                       env=_env_sub(fix["env"]), timeout=60)
    try:
        return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
    except Exception:  # noqa: BLE001
        return ""


def _mcp(fix, comp: str, chiamate, cwd=None, sid=None):
    """Le risposte del server MCP lanciato con la cwd dentro `comp` e
    `CLAUDE_CODE_SESSION_ID` finto, una per chiamata: `(isError, testo)`."""
    righe = [{"jsonrpc": "2.0", "id": 0, "method": "initialize",
              "params": {"protocolVersion": "2025-06-18"}}]
    for i, (nome, args) in enumerate(chiamate, 1):
        righe.append({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                      "params": {"name": nome, "arguments": args}})
    env = dict(_env_sub(fix["env"]), CLAUDE_CODE_SESSION_ID=sid or fix["ids"][comp])
    p = subprocess.run([PYTHON, str(RADICE / "bin" / "plancia-mcp")],
                       input="\n".join(json.dumps(r) for r in righe) + "\n",
                       capture_output=True, text=True, timeout=180,
                       cwd=str(cwd or fix["dirs"][comp]), env=env)
    risposte = {}
    for linea in p.stdout.splitlines():
        try:
            d = json.loads(linea)
        except ValueError:
            continue
        risposte[d.get("id")] = d
    fuori = []
    for i in range(1, len(chiamate) + 1):
        try:
            res = risposte[i]["result"]
            fuori.append((bool(res.get("isError")), res["content"][0]["text"]))
        except Exception:  # noqa: BLE001
            fuori.append((True, "<nessuna risposta> " + (p.stderr or "")[-400:]))
    return fuori


class _Server:
    """`plancia serve --no-sync` su una porta libera, con l'ambiente isolato."""

    def __init__(self, fix):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.porta = s.getsockname()[1]
        s.close()
        self.fix = fix
        self.p = subprocess.Popen(
            [PYTHON, str(RADICE / "bin" / "plancia"), "serve", "--port", str(self.porta),
             "--no-sync"], env=_env_sub(fix["env"]), stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE)
        self.pronto = False
        for _ in range(100):
            try:
                self.get("/api/status")
                self.pronto = True
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        # il token nasce alla prima pagina servita
        try:
            self.get("/", testo=True)
            self.token = Path(fix["env"]["PLANCIA_HOME"], "token").read_text().strip()
        except Exception:  # noqa: BLE001
            self.token = ""

    def get(self, path, testo=False):
        """`(codice, corpo)`: il corpo e' il testo grezzo (i confronti si fanno
        su tutto il corpo), o il JSON con `testo=False`."""
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d%s" % (self.porta, path),
                                        timeout=60) as r:
                corpo, codice = r.read().decode("utf-8"), r.status
        except urllib.error.HTTPError as e:
            corpo, codice = e.read().decode("utf-8"), e.code
        return codice, (corpo if testo else json.loads(corpo))

    def scrivi(self, metodo, path, body):
        req = urllib.request.Request(
            "http://127.0.0.1:%d%s" % (self.porta, path),
            data=json.dumps(body).encode("utf-8"), method=metodo,
            headers={"Content-Type": "application/json", "X-Plancia-Token": self.token})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def chiudi(self):
        self.p.terminate()
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.p.kill()


def _senza(testo: str, altri) -> bool:
    """`testo` non nomina nessuno dei marcatori di `altri` (senza distinzione di
    maiuscole: vale anche per i percorsi e le chiavi)."""
    t = testo.lower()
    return not any(MARCHI[a].lower() in t for a in altri)


def _rifiuto(esito) -> bool:
    err, testo = esito
    return err and "compartimento" in testo.lower()


# --------------------------------------------------------------------------
# le prove
# --------------------------------------------------------------------------

def esegui(prova) -> None:
    # Su Windows i compartimenti sono spenti (piattaforma.compartimenti_supportati):
    # gira davvero solo la parte "senza compartimenti", il resto si segna saltato,
    # controllo per controllo, con lo stesso totale di macOS e Linux (vedi _saltati.py).
    reale = prova
    prova = _saltati.Contatore(reale)
    base = Path(tempfile.mkdtemp(prefix="plancia-prova-comp-"))
    server = None
    try:
        fix = _prepara(base)
        if not fix["fixture_ok"]:
            prova("l'archivio finto si costruisce", False, fix["fixture_err"])
            return
        env, w = fix["env"], fix["w"]

        def altri(c):
            return [x for x in MARCHI if x != c]

        # ---- senza config: tutto come prima ---------------------------------
        _scrivi_config(env)
        subprocess.run([PYTHON, str(RADICE / "bin" / "plancia"), "briefing"],
                       env=_env_sub(env), capture_output=True, timeout=120)
        h = _hook(fix, "predefinito")
        prova("senza compartimenti il briefing di SessionStart e' quello di sempre "
              "(vede tutti i progetti)",
              "QUERCIA" in h["testo"] and "FAGGIO" in h["testo"] and "SALICE" in h["testo"],
              h["testo"][:300])
        prova("senza compartimenti l'hook non lascia nessun file di briefing per compartimento",
              not list(Path(env["PLANCIA_HOME"]).glob("briefing.*.md")))
        r = _richiamo(fix, "predefinito", "come si prepara il risotto allo %s" % PAROLA_ALFA_1)
        prova("senza compartimenti il richiamo e' quello di sempre (trova la memoria "
              "scritta in un'altra cartella)", "QUERCIA" in r, r[:200])
        mcp = _mcp(fix, "predefinito", [("plancia_projects", {})])
        prova("senza compartimenti l'MCP vede tutti i progetti",
              all(m in mcp[0][1] for m in ("QUERCIA", "FAGGIO", "SALICE")), mcp[0][1][:200])
        srv = _Server(fix)
        server = srv
        prova("il server della dashboard parte", srv.pronto)
        c, d = srv.get("/api/compartimenti")
        prova("senza compartimenti /api/compartimenti dice che non c'e' niente da scegliere",
              c == 200 and d.get("attivo") is False and d.get("elenco") == [], str((c, d)))
        c, corpo = srv.get("/api/projects", testo=True)
        prova("senza compartimenti la dashboard mostra tutti i progetti",
              c == 200 and all(m in corpo for m in ("QUERCIA", "FAGGIO", "SALICE")), corpo[:200])
        c, corpo = srv.get("/api/projects?compartimento=alfa", testo=True)
        prova("senza compartimenti `?compartimento=` non cambia niente",
              c == 200 and "FAGGIO" in corpo and "QUERCIA" in corpo, corpo[:200])
        _scrivi_config(env, comp={"predefinito": {}})
        c, d = srv.get("/api/compartimenti")
        prova("con la sola voce `predefinito` non ci sono compartimenti da scegliere",
              c == 200 and d.get("attivo") is False, str((c, d)))
        c, corpo = srv.get("/api/projects", testo=True)
        prova("con la sola voce `predefinito` la dashboard mostra tutto",
              "QUERCIA" in corpo and "FAGGIO" in corpo and "SALICE" in corpo)

        # ---- la risposta a voce, senza compartimenti: il prompt arriva INTERO al modello.
        # Non c'entra coi compartimenti, quindi si prova anche su Windows: li' un `claude.cmd` di
        # npm passa da cmd.exe, che taglia un argomento alla prima riga a capo, e Plancia passa
        # il prompt nello stdin (`piattaforma.prompt_da_stdin`). Prima la piattaforma di chi
        # gira, poi (su macOS e Linux) la stessa strada con Windows imitato da
        # PLANCIA_PIATTAFORMA, cosi' anche li' si vede che lo stdin arriva al finto.
        segnale = base / "claude-chiamato"
        _prova_voce_intera(prova, srv, segnale, "voce senza compartimenti",
                           da_stdin=_saltati.WIN)
        if not _saltati.WIN:
            fix_win = dict(fix, env=dict(env, PLANCIA_PIATTAFORMA="windows"))
            srv_win = _Server(fix_win)
            try:
                _prova_voce_intera(prova, srv_win, segnale,
                                   "voce senza compartimenti (Windows imitato, prompt su stdin)",
                                   da_stdin=True)
            finally:
                srv_win.chiudi()
        else:
            # lo stesso numero di controlli su ogni sistema (il conteggio dei saltati)
            for _ in range(_CONTROLLI_VOCE_INTERA):
                prova("voce senza compartimenti (Windows imitato): saltato su Windows, "
                      "e' la strada di questo sistema", True, "saltato: e' gia' Windows")

        if _saltati.WIN:
            # Windows: i compartimenti nominati sono spenti, niente da provare oltre
            _saltati.salta_il_resto("compartimenti-plancia", prova)
            _saltati.chiudi("compartimenti-plancia", prova, reale)
            return

        # ---- compartimenti configurati (guardiano spento: E1 non dipende da E3)
        _scrivi_config(env, comp=_config_comp(w))
        subprocess.run([PYTHON, str(RADICE / "bin" / "plancia"), "briefing"],
                       env=_env_sub(env), capture_output=True, timeout=120)

        # briefing
        for comp in ("alfa", "predefinito", "beta"):
            h = _hook(fix, comp)
            prova("briefing: la sessione di %s vede il proprio lavoro" % comp,
                  MARCHI[comp] in h["testo"], h["testo"][:300] or h["err"][-300:])
            prova("briefing: la sessione di %s non vede niente degli altri compartimenti"
                  % comp, _senza(h["testo"], altri(comp)), h["testo"][:400])
        h = _hook(fix, "predefinito", cwd=w)
        prova("briefing: una sessione del predefinito aperta nel contenitore vede il "
              "proprio progetto nell'avviso", "faggio" in h["testo"].lower(),
              h["testo"][-400:])
        prova("briefing: l'avviso del contenitore non nomina i progetti dei nominati",
              _senza(h["testo"], ["alfa", "beta"]), h["testo"][-400:])
        h = _hook(fix, "alfa", cwd=w)
        prova("briefing: una sessione di alfa aperta nel contenitore vede il suo progetto "
              "e non quelli degli altri",
              "quercia" in h["testo"].lower() and _senza(h["testo"], ["beta", "predefinito"]),
              h["testo"][-400:])
        stale = Path(env["PLANCIA_HOME"]) / "briefing.md"
        stale.write_text("VECCHIO QUERCIA FAGGIO SALICE\n", "utf-8")
        Path(env["PLANCIA_HOME"], "briefing.predefinito.md").unlink(missing_ok=True)
        h = _hook(fix, "predefinito")
        prova("briefing: con i compartimenti attivi l'hook non legge mai il "
              "briefing.md non separato (un file rimasto da prima non passa)",
              "VECCHIO" not in h["testo"], h["testo"][:200])
        stale.write_text("VECCHIO QUERCIA FAGGIO SALICE\n", "utf-8")
        subprocess.run([PYTHON, str(RADICE / "bin" / "plancia"), "briefing"],
                       env=_env_sub(env), capture_output=True, timeout=120)
        prova("briefing: con i compartimenti attivi il `briefing.md` non separato non si "
              "scrive piu' e quello rimasto da prima si toglie",
              not stale.exists(), stale.read_text("utf-8")[:100] if stale.exists() else "")
        h = _hook(fix, "alfa", evento="SessionEnd")
        prova("briefing: l'hook di chiusura non stampa niente", h["uscita"].strip() == "",
              h["uscita"][:100])

        # richiamo (il caso del 29/09)
        r = _richiamo(fix, "predefinito", "come si prepara il risotto allo %s" % PAROLA_ALFA_1)
        prova("richiamo: una sessione del predefinito NON riceve la memoria automatica "
              "di alfa (specchio della cartella di alfa)", "QUERCIA" not in r, r[:300])
        r = _richiamo(fix, "predefinito", "come si usa il %s nelle ricette" % PAROLA_ALFA_2)
        prova("richiamo: ne' quella dello specchio di una cartella discendente di alfa",
              "QUERCIA" not in r, r[:300])
        r = _richiamo(fix, "predefinito", "come si usa il %s nelle ricette" % PAROLA_ALFA_3)
        prova("richiamo: la memoria nello specchio di alfa e' di alfa anche se il suo scope "
              "non lo dice (conta il percorso del file)", "QUERCIA" not in r, r[:300])
        r = _richiamo(fix, "predefinito", "come si usa il %s nei dolci" % PAROLA_PRED,
                      cwd=fix["w"] / "pred")
        prova("richiamo: la sessione del predefinito riceve ancora le memorie del "
              "predefinito", "FAGGIO" in r and "cardamomo" in r, r[:300])
        r = _richiamo(fix, "alfa", "come si usa il %s nei dolci" % PAROLA_PRED)
        prova("richiamo: una sessione di alfa NON riceve le memorie del predefinito",
              "FAGGIO" not in r, r[:300])
        r = _richiamo(fix, "alfa", "come si usa il %s nelle ricette" % PAROLA_ALFA_2)
        prova("richiamo: una sessione di alfa riceve le proprie memorie scritte in altre "
              "cartelle di alfa", "QUERCIA" in r and "peperoncino" in r, r[:300])
        r = _richiamo(fix, "beta", "come si usa il %s nelle ricette" % PAROLA_ALFA_2)
        prova("richiamo: una sessione di beta NON riceve le memorie di alfa",
              "QUERCIA" not in r, r[:300])
        r = _richiamo(fix, "alfa", "come si prepara il risotto allo %s" % PAROLA_ALFA_1,
                      cwd=fix["w"] / "alfa")
        prova("richiamo: la memoria della cartella in cui la sessione e' aperta non si "
              "ripete (la carica gia' Claude Code)", "zafferano" not in r, r[:300])

        # MCP
        s_alfa = _mcp(fix, "alfa", [
            ("plancia_projects", {}),
            ("plancia_tasks", {"status": "tutti"}),
            ("plancia_search", {"query": "ciliegio"}),
            ("plancia", {"azione": "sessions"}),
            ("plancia", {"azione": "memory", "query": "regola"}),
            ("plancia", {"azione": "briefing"}),
            ("plancia_briefing", {}),
            ("plancia", {"azione": "posts"}),
            ("plancia", {"azione": "eventi"}),
            ("plancia", {"azione": "lavagna"}),
            ("plancia", {"azione": "recap"}),
            ("plancia_search", {"query": "QUERCIA"}),
            ("plancia_search", {"query": "FAGGIO"}),
            ("plancia", {"azione": "lanci"}),
        ])
        nomi_call = ["projects", "tasks", "search ciliegio", "sessions", "memory",
                     "briefing", "plancia_briefing", "posts", "eventi", "lavagna", "recap",
                     "search QUERCIA", "search FAGGIO", "lanci"]
        for (err, testo), n in zip(s_alfa, nomi_call):
            prova("MCP alfa: %s non contiene niente degli altri compartimenti" % n,
                  _senza(testo, altri("alfa")), testo[:300])
        prova("MCP alfa: i progetti sono solo quelli di alfa",
              "QUERCIA" in s_alfa[0][1], s_alfa[0][1][:200])
        prova("MCP alfa: i task sono quelli di alfa (con progetto, solo sessione, solo "
              "progetto)", all(x in s_alfa[1][1] for x in (
                  "task QUERCIA con progetto", "task QUERCIA solo sessione",
                  "task QUERCIA solo progetto")), s_alfa[1][1][:300])
        prova("MCP alfa: la ricerca nei turni trova il turno di alfa",
              "QUERCIA parlava" in s_alfa[2][1], s_alfa[2][1][:300])
        prova("MCP alfa: la ricerca di una parola degli altri non trova niente",
              s_alfa[12][1].strip() in ("nessun risultato",) or _senza(s_alfa[12][1], ["predefinito"]),
              s_alfa[12][1][:200])
        prova("MCP alfa: il briefing esteso e' quello di alfa",
              "QUERCIA" in s_alfa[6][1], s_alfa[6][1][:200])
        prova("MCP alfa: la lavagna e i lanci mostrano quelli di alfa",
              "voce lavagna QUERCIA" in s_alfa[9][1] and "QUERCIA lancio fallito" in s_alfa[13][1],
              s_alfa[9][1][:150] + s_alfa[13][1][:150])
        prova("MCP alfa: la ricerca delle schede trova le schede di alfa (task e memoria)",
              "task QUERCIA" in s_alfa[11][1], s_alfa[11][1][:200])

        s_pred = _mcp(fix, "predefinito", [
            ("plancia_projects", {}),
            ("plancia_tasks", {"status": "tutti"}),
            ("plancia_search", {"query": "ciliegio"}),
            ("plancia", {"azione": "sessions"}),
            ("plancia", {"azione": "memory", "query": "regola"}),
            ("plancia_briefing", {}),
            ("plancia", {"azione": "posts"}),
            ("plancia", {"azione": "eventi"}),
            ("plancia", {"azione": "lavagna"}),
            ("plancia", {"azione": "recap"}),
            ("plancia", {"azione": "lanci"}),
        ])
        for (err, testo), n in zip(s_pred, ["projects", "tasks", "search", "sessions",
                                            "memory", "briefing", "posts", "eventi",
                                            "lavagna", "recap", "lanci"]):
            prova("MCP predefinito: %s non contiene niente dei nominati" % n,
                  _senza(testo, ["alfa", "beta"]), testo[:300])
        prova("MCP predefinito: vede il proprio lavoro (progetti, task senza sessione, "
              "task solo con progetto)",
              "FAGGIO" in s_pred[0][1] and "task FAGGIO libero" in s_pred[1][1]
              and "task FAGGIO solo progetto" in s_pred[1][1], s_pred[1][1][:300])
        prova("MCP predefinito: la ricerca nei turni trova il proprio turno",
              "FAGGIO parlava" in s_pred[2][1], s_pred[2][1][:300])
        prova("MCP predefinito: la lavagna e i lanci mostrano quelli del predefinito",
              "voce lavagna FAGGIO" in s_pred[8][1] and "FAGGIO lancio fallito" in s_pred[10][1],
              s_pred[8][1][:150] + s_pred[10][1][:150])

        # scritture incrociate
        idp = None
        for (err, testo) in _mcp(fix, "predefinito", [("plancia_tasks", {"status": "tutti"})]):
            try:
                idp = [t["id"] for t in json.loads(testo) if "FAGGIO con progetto" in t["title"]][0]
            except Exception:  # noqa: BLE001
                pass
        ida = None
        for (err, testo) in _mcp(fix, "alfa", [("plancia_tasks", {"status": "tutti"})]):
            try:
                ida = [t["id"] for t in json.loads(testo) if "QUERCIA con progetto" in t["title"]][0]
            except Exception:  # noqa: BLE001
                pass
        prova("gli id dei task di prova si trovano", idp is not None and ida is not None,
              str((idp, ida)))
        con = _apri(env)
        lanci_prima = con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        stato_prima = con.execute("SELECT status FROM tasks WHERE id=?", (idp,)).fetchone()[0]
        con.close()
        x = _mcp(fix, "alfa", [
            ("plancia_task_add", {"title": "task incrociato da alfa", "project": "faggio"}),
            ("plancia_project_update", {"project": "faggio", "next_action": "scritto da alfa"}),
            ("plancia_task_update", {"id": idp, "status": "fatto"}),
            ("plancia_log", {"title": "nota incrociata da alfa", "project": "faggio"}),
            ("plancia_post_add", {"text": "post incrociato da alfa", "project": "faggio"}),
            ("plancia_manda", {"titolo": "lavoro incrociato da alfa", "progetto": "faggio"}),
            ("plancia_manda", {"titolo": "lavoro senza progetto da alfa"}),
            ("plancia", {"azione": "riprendi", "id": idp}),
            ("plancia_project_update", {"project": "salice", "next_action": "da alfa a beta"}),
        ])
        for i, n in enumerate(["task_add", "project_update", "task_update", "log", "post_add",
                               "manda", "manda senza progetto", "riprendi", "project_update beta"]):
            prova("MCP alfa: %s su un oggetto di un altro compartimento e' rifiutato con un "
                  "messaggio chiaro" % n, _rifiuto(x[i]), str(x[i])[:250])
        y = _mcp(fix, "predefinito", [
            ("plancia_task_add", {"title": "task incrociato dal predefinito", "project": "quercia"}),
            ("plancia_project_update", {"project": "quercia", "next_action": "scritto dal predefinito"}),
            ("plancia_task_update", {"id": ida, "status": "fatto"}),
            ("plancia", {"azione": "tasks"}),
        ])
        for i, n in enumerate(["task_add", "project_update", "task_update"]):
            prova("MCP predefinito: %s su un oggetto di alfa e' rifiutato con un messaggio "
                  "chiaro" % n, _rifiuto(y[i]), str(y[i])[:250])
        prova("MCP predefinito: una scrittura rifiutata non lascia traccia in lettura",
              "incrociato" not in y[3][1] and "scritto dal" not in y[3][1], y[3][1][:200])
        # a scritture fatte, lo stato vero: niente e' cambiato
        con = _apri(env)
        prova("le scritture rifiutate non hanno toccato l'archivio (task, progetto, "
              "note, lanci)",
              con.execute("SELECT COUNT(*) FROM tasks WHERE title LIKE '%incrociato%'").fetchone()[0] == 0
              and con.execute("SELECT next_action FROM projects WHERE key='faggio'").fetchone()[0] == "passo FAGGIO"
              and con.execute("SELECT status FROM tasks WHERE id=?", (idp,)).fetchone()[0] == stato_prima
              and con.execute("SELECT COUNT(*) FROM events WHERE title LIKE '%incrociata%'").fetchone()[0] == 0
              and con.execute("SELECT COUNT(*) FROM posts WHERE text LIKE '%incrociato%'").fetchone()[0] == 0
              and con.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == lanci_prima)
        prova("nessun agente vero e' stato lanciato (il `claude` finto non e' stato chiamato)",
              not (base / "claude-chiamato").exists())
        con.close()
        # un lancio dal proprio compartimento riesce, e nel registro degli eventi
        # il progetto e' la chiave (non l'id)
        m = _mcp(fix, "predefinito", [("plancia_manda", {"titolo": "lavoro del predefinito",
                                                          "progetto": "faggio"})])
        prova("MCP predefinito: plancia_manda su un proprio progetto parte (torna l'id del "
              "lancio, nella cartella del progetto)",
              not m[0][0] and '"run"' in m[0][1] and "faggio" in m[0][1], str(m))
        try:
            ev = [json.loads(r) for r in (Path(env["PLANCIA_HOME"]) / "eventi.jsonl"
                                          ).read_text().splitlines()]
            avviato = [e for e in ev if e.get("tipo") == "lavoro.avviato"][-1]
        except Exception:  # noqa: BLE001
            avviato = {}
        prova("MCP predefinito: il lancio porta nel registro degli eventi la chiave del progetto",
              avviato.get("progetto") == "faggio", str(avviato)[:200])

        # scritture nel proprio compartimento: riescono e restano nel proprio
        z = _mcp(fix, "alfa", [
            ("plancia_task_add", {"title": "task nuovo QUERCIA da mcp", "project": "quercia"}),
            ("plancia_task_add", {"title": "task nuovo QUERCIA senza progetto"}),
            ("plancia_log", {"title": "nota nuova QUERCIA senza progetto"}),
            ("plancia_post_add", {"text": "post nuovo QUERCIA senza progetto"}),
            ("plancia_project_update", {"project": "quercia", "next_action": "nuovo passo QUERCIA"}),
        ])
        prova("MCP alfa: le scritture nel proprio compartimento riescono",
              all(not e for e, _ in z), str(z)[:300])
        pred_dopo = _mcp(fix, "predefinito", [
            ("plancia_tasks", {"status": "tutti"}), ("plancia", {"azione": "eventi"}),
            ("plancia", {"azione": "posts"}), ("plancia_projects", {}), ("plancia_briefing", {})])
        prova("cio' che alfa scrive (task, nota, post, progetto) non compare al predefinito",
              all(_senza(t, ["alfa"]) for _, t in pred_dopo),
              "; ".join(t[:120] for _, t in pred_dopo if not _senza(t, ["alfa"])))
        alfa_dopo = _mcp(fix, "alfa", [
            ("plancia_tasks", {"status": "tutti"}), ("plancia", {"azione": "eventi"}),
            ("plancia", {"azione": "posts"}), ("plancia_projects", {})])
        prova("cio' che alfa scrive compare ad alfa (anche senza progetto: la sessione "
              "lo dice)", "task nuovo QUERCIA senza progetto" in alfa_dopo[0][1]
              and "post nuovo QUERCIA senza progetto" in alfa_dopo[2][1]
              and "nuovo passo QUERCIA" in alfa_dopo[3][1], str(alfa_dopo)[:400])
        # la nota senza progetto sta nella tabella degli eventi, che l'MCP non
        # legge: si guarda dalla dashboard, che e' la vista di chi controlla
        _, ev_a = server.get("/api/events?compartimento=alfa", testo=True)
        _, ev_p = server.get("/api/events", testo=True)
        prova("la nota scritta da alfa senza progetto compare in alfa e non nel predefinito",
              "nota nuova QUERCIA senza progetto" in ev_a
              and "nota nuova QUERCIA senza progetto" not in ev_p, ev_a[:200])

        # una sessione con segnali di due nominati non vede niente
        _scrivi_config(env, comp=_config_comp(w, sessioni_beta=[fix["ids"]["alfa"]]))
        inc = _mcp(fix, "alfa", [("plancia_projects", {}), ("plancia_tasks", {}),
                                 ("plancia_task_add", {"title": "da una sessione incerta"})])
        prova("MCP: una sessione con segnali di due compartimenti non vede niente e non scrive",
              all(e and "compartimenti" in t for e, t in inc), str(inc)[:300])
        h = _hook(fix, "alfa")
        prova("briefing: una sessione con segnali di due compartimenti non riceve niente "
              "(ne' briefing ne' avviso)", h["testo"].strip() == "", h["testo"][:200])
        r = _richiamo(fix, "alfa", "come si usa il %s nelle ricette" % PAROLA_ALFA_2)
        prova("richiamo: una sessione con segnali di due compartimenti non riceve niente",
              r == "", r[:200])
        _scrivi_config(env, comp=_config_comp(w))

        # dashboard
        srv = server
        c, d = srv.get("/api/compartimenti")
        prova("dashboard: /api/compartimenti elenca il predefinito e i nominati della config, "
              "e il predefinito e' il default",
              d.get("attivo") is True and d.get("elenco") == ["predefinito", "alfa", "beta"]
              and d.get("scelto") == "predefinito", str(d))
        c, d = srv.get("/api/compartimenti?compartimento=beta")
        prova("dashboard: /api/compartimenti riporta la scelta", d.get("scelto") == "beta", str(d))
        rotte = ["/api/overview", "/api/projects", "/api/projects?albero=1",
                 "/api/tasks?status=tutti", "/api/posts", "/api/sessions", "/api/events",
                 "/api/knowledge", "/api/memoria/mappa", "/api/proposte", "/api/lavagna",
                 "/api/runs", "/api/eventi", "/api/agents", "/api/search?q=ciliegio",
                 "/api/search?q=QUERCIA", "/api/search?q=FAGGIO", "/api/prossimi",
                 "/api/briefing", "/api/capabilities", "/api/recap?solo_cache=1",
                 "/api/projects/quercia", "/api/projects/faggio", "/api/projects/salice",
                 "/api/status"]
        for comp in ("predefinito", "alfa", "beta"):
            sel = "" if comp == "predefinito" else "compartimento=%s" % comp
            for rotta in rotte:
                url = rotta + (("&" if "?" in rotta else "?") + sel if sel else "")
                c, corpo = srv.get(url, testo=True)
                if rotta.startswith("/api/projects/") and c == 404:
                    # il progetto di un altro non esiste per chi guarda
                    prova("dashboard %s: %s di un altro compartimento risponde 404" % (comp, rotta),
                          MARCHI[comp].lower() not in rotta.lower(), "%s %s" % (c, corpo[:100]))
                    continue
                prova("dashboard %s: %s non contiene niente degli altri compartimenti"
                      % (comp, rotta), c == 200 and _senza(corpo, altri(comp)),
                      "%s %s" % (c, corpo[:200]))
        for comp in ("predefinito", "alfa", "beta"):
            sel = "" if comp == "predefinito" else "?compartimento=%s" % comp
            for rotta, cosa in (("/api/runs", "lancio fallito"), ("/api/lavagna", "voce lavagna"),
                                ("/api/capabilities", "skill"), ("/api/proposte", ""),
                                ("/api/events", "commit"), ("/api/sessions", "sessione")):
                c, corpo = srv.get(rotta + sel, testo=True)
                prova("dashboard %s: %s mostra le cose di %s (non e' vuota)"
                      % (comp, rotta, comp), MARCHI[comp] in corpo, corpo[:200])
        c, corpo = srv.get("/api/projects?albero=1&compartimento=alfa", testo=True)
        prova("dashboard: un progetto di alfa figlio di un'area del predefinito resta "
              "nell'albero di alfa (e' un progetto senza padre per chi guarda alfa)",
              c == 200 and "QUERCIA progetto" in corpo and "FAGGIO" not in corpo, corpo[:300])
        c, corpo = srv.get("/api/prossimi?compartimento=alfa", testo=True)
        prova("dashboard: i prossimi di alfa non dicono l'area del predefinito",
              "QUERCIA" in corpo and "FAGGIO" not in corpo, corpo[:300])
        c, corpo = srv.get("/api/projects", testo=True)
        prova("dashboard: senza parametro e' il predefinito (FAGGIO si', QUERCIA no)",
              "FAGGIO" in corpo and "QUERCIA" not in corpo)
        c, corpo = srv.get("/api/projects?compartimento=alfa", testo=True)
        prova("dashboard: ?compartimento=alfa mostra alfa", "QUERCIA" in corpo, corpo[:200])
        c, corpo = srv.get("/api/tasks?status=tutti&compartimento=alfa", testo=True)
        prova("dashboard: i task di alfa sono tutti e tre quelli di alfa",
              all(x in corpo for x in ("solo sessione", "solo progetto", "con progetto")),
              corpo[:300])
        c, corpo = srv.get("/api/overview?compartimento=alfa", testo=True)
        ov = json.loads(corpo)
        prova("dashboard: l'overview di alfa conta solo le cose di alfa",
              ov["stats"]["progetti_attivi"] == 1 and len(ov["progetti"]) == 1
              and ov["stats"]["sessioni_totali"] == 1, str(ov["stats"])[:300])
        c, corpo = srv.get("/api/search?q=ciliegio&compartimento=alfa", testo=True)
        prova("dashboard: la ricerca nei turni di alfa trova il turno di alfa e basta",
              "QUERCIA parlava" in corpo and "FAGGIO" not in corpo and "SALICE" not in corpo,
              corpo[:300])
        c, corpo = srv.get("/api/projects?compartimento=inesistente", testo=True)
        prova("dashboard: un compartimento sconosciuto e' un errore, non il predefinito",
              c == 400, "%s %s" % (c, corpo[:100]))
        # la cache del riepilogo: un sync (recap.prepara) la scrive SENZA separare, e
        # con i compartimenti attivi non deve arrivare a nessuno; ogni vista ha la sua
        con = _apri(env)
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('recap_testo', "
                    "'CACHE NON SEPARATA con QUERCIA e FAGGIO e SALICE')")
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('recap_lingua', 'it')")
        con.commit()
        con.close()
        for comp in ("predefinito", "alfa", "beta"):
            sel = "" if comp == "predefinito" else "&compartimento=" + comp
            c, corpo = srv.get("/api/recap?solo_cache=1&lang=it" + sel, testo=True)
            prova("dashboard %s: la cache del riepilogo scritta senza separare non arriva" % comp,
                  c == 200 and "CACHE NON SEPARATA" not in corpo, corpo[:200])
        c, d = srv.scrivi("POST", "/api/recap?compartimento=alfa", {"voce": False, "lang": "it"})
        c2, corpo_a = srv.get("/api/recap?solo_cache=1&lang=it&compartimento=alfa", testo=True)
        c3, corpo_p = srv.get("/api/recap?solo_cache=1&lang=it", testo=True)
        prova("dashboard: il riepilogo di alfa si costruisce e resta nella cache di alfa",
              c == 200 and c2 == 200 and json.loads(corpo_a).get("testo")
              and _senza(corpo_a, ["predefinito", "beta"]), "%s %s" % (c, corpo_a[:200]))
        prova("dashboard: la cache del riepilogo di alfa non compare al predefinito",
              c3 == 200 and "QUERCIA" not in corpo_p, corpo_p[:200])
        con = _apri(env)
        chiavi = {r[0] for r in con.execute("SELECT key FROM meta")}
        con.close()
        prova("dashboard: le cache per compartimento stanno sotto la chiave `<chiave>@<nome>` "
              "e il server non riscrive quella non separata",
              "recap_testo@alfa" in chiavi, str(sorted(chiavi))[:300])
        c, corpo = srv.get("/api/proposte?compartimento=alfa", testo=True)
        con = _apri(env)
        chiavi = {r[0] for r in con.execute("SELECT key FROM meta")}
        raw = con.execute("SELECT value FROM meta WHERE key='recap_testo'").fetchone()
        con.close()
        prova("dashboard: le proposte di alfa stanno nella cache di alfa",
              "proposte@alfa" in chiavi, str(sorted(chiavi))[:300])
        prova("dashboard: il server non tocca la cache non separata del riepilogo",
              raw is not None and raw[0].startswith("CACHE NON SEPARATA"), str(raw))
        # cio' che nasce in una vista e' di quella vista
        c, d = srv.scrivi("POST", "/api/tasks?compartimento=alfa",
                          {"title": "task dalla vista di alfa NUOVOALFA"})
        c2, d2 = srv.scrivi("POST", "/api/posts?compartimento=alfa",
                            {"text": "post dalla vista di alfa NUOVOALFA"})
        c3, d3 = srv.scrivi("POST", "/api/projects?compartimento=alfa",
                            {"name": "progetto NUOVOALFA", "key": "nuovoalfa"})
        c4, d4 = srv.scrivi("POST", "/api/events?compartimento=alfa",
                            {"title": "nota dalla vista di alfa NUOVOALFA"})
        prova("dashboard: creare in una vista riesce", (c, c2, c3, c4) == (200, 200, 200, 200),
              str((c, c2, c3, c4, d, d2, d3, d4))[:300])
        for rotta in ("/api/tasks?status=tutti", "/api/posts", "/api/projects", "/api/events"):
            _, in_alfa = srv.get(rotta + "&compartimento=alfa" if "?" in rotta
                                 else rotta + "?compartimento=alfa", testo=True)
            _, in_pred = srv.get(rotta, testo=True)
            prova("dashboard: quello che nasce nella vista di alfa (%s) compare in alfa e non "
                  "nel predefinito" % rotta,
                  "NUOVOALFA" in in_alfa.replace("nuovoalfa", "NUOVOALFA")
                  and "NUOVOALFA" not in in_pred.replace("nuovoalfa", "NUOVOALFA"),
                  in_alfa[:200])
        c, d = srv.scrivi("POST", "/api/tasks?compartimento=inesistente", {"title": "x"})
        prova("dashboard: creare in un compartimento sconosciuto e' un errore", c == 400, str((c, d)))

        # config rotta: l'ultima copia valida
        cfg_path = Path(env["PLANCIA_HOME"], "config.json")
        valida = cfg_path.read_text("utf-8")
        cfg_path.write_text("{ questo non e' json", "utf-8")
        c, corpo = srv.get("/api/projects", testo=True)
        prova("config rotta: si usa l'ultima copia valida (il predefinito non vede alfa)",
              c == 200 and "FAGGIO" in corpo and "QUERCIA" not in corpo, corpo[:200])
        h = _hook(fix, "predefinito")
        prova("config rotta: anche l'hook usa l'ultima copia valida",
              "QUERCIA" not in h["testo"], h["testo"][:200])
        cfg_path.write_text(valida, "utf-8")

        # niente e' rimasto aperto senza motivo
        srv.chiudi()
        server = None

        # le guardie senza prova del primo giro e gli indici FTS grandi
        _prova_guardie(prova, base)

        # il terzo giro: il comando da terminale, i lanci, il registro lungo
        _prova_terzo_giro(prova, base)

        # archivio grande: quanto costa filtrare
        _prova_archivio_grande(prova, base)

        segnale = base / "claude-chiamato"
        _prova_regole(prova)
        prova("nessuna prova ha lanciato un `claude` oltre a quello del lancio proprio "
              "(al piu' uno: il server MCP esce prima che il filo lo lanci)",
              not segnale.exists() or len(segnale.read_text().splitlines()) <= 1)
        _saltati.chiudi("compartimenti-plancia", prova, reale)
    finally:
        if server is not None:
            server.chiudi()
        shutil.rmtree(base, ignore_errors=True)


def _prova_regole(prova) -> None:
    """La regola di chi vede cosa, provata da sola (vale per il briefing, il
    richiamo, l'MCP e la dashboard). Importa il modulo nuovo: sul commit di base
    non esiste e la prova e' rossa."""
    try:
        from plancia import compartimenti_viste as v
    except ImportError as exc:
        prova("il modulo compartimenti_viste esiste", False, str(exc))
        return
    P, I = v.PREDEFINITO, v.INCERTO
    prova("regola agente: il predefinito vede solo cio' che non e' di nessuno",
          v.visibile(frozenset(), P) and not v.visibile(frozenset({"alfa"}), P)
          and not v.visibile(frozenset({"alfa", "beta"}), P))
    prova("regola agente: un nominato vede solo cio' che e' esattamente suo",
          v.visibile(frozenset({"alfa"}), "alfa") and not v.visibile(frozenset(), "alfa")
          and not v.visibile(frozenset({"alfa", "beta"}), "alfa")
          and not v.visibile(frozenset({"beta"}), "alfa"))
    prova("regola agente: chi e' incerto non vede niente, nemmeno cio' che non e' di nessuno",
          not v.visibile(frozenset(), I) and not v.visibile(frozenset({"alfa"}), I))
    prova("regola dashboard: un oggetto di due nominati compare in tutti e due e mai nel "
          "predefinito; il predefinito vede solo cio' che non e' di nessuno",
          v.visibile(frozenset({"alfa", "beta"}), "alfa", True)
          and v.visibile(frozenset({"alfa", "beta"}), "beta", True)
          and not v.visibile(frozenset({"alfa", "beta"}), P, True)
          and v.visibile(frozenset(), P, True) and not v.visibile(frozenset(), "alfa", True))
    prova("etichetta: nessun nome e' il predefinito, uno e' lui, due sono incerto",
          v.etichetta([]) == P and v.etichetta(["alfa"]) == "alfa"
          and v.etichetta(["alfa", "beta"]) == I and v.etichetta(["alfa", "alfa"]) == "alfa")
    a, b = v.file_briefing("/d", "alfa"), v.file_briefing("/d", "a/b")
    prova("il nome del file di briefing non esce dalla cartella e due nomi diversi non "
          "finiscono nello stesso file",
          a == "/d/briefing.alfa.md" and os.path.dirname(b) == "/d"
          and b != v.file_briefing("/d", "a_b") and "/" not in os.path.basename(b))


_SCRIPT_INDICI = r"""
import json, os, sys
sys.path.insert(0, "__RADICE__")
from plancia import store, turni
spec = json.loads(os.environ["FIX"])
conn = store.connect(); store.init_db(conn)
ts = "2026-09-20T09:00:00Z"
turni.prepara(conn)

def turno(testo, sid, percorso):
    conn.execute(
        "INSERT INTO turni_fts(testo, sessione, ruolo, ts, progetto, percorso, riga) "
        "VALUES(?,?,?,?,?,?,?)", (testo, sid, "user", ts, "etichetta", percorso, 1))

# 700 turni del predefinito che nominano la parola piu' volte, e uno solo di
# alfa che la nomina una volta in un testo lungo: per rango sta in fondo
for i in range(700):
    turno("FAGGIO ginestra ginestra ginestra ginestra numero %d" % i,
          spec["id_pred"], spec["file_pred"])
turno("QUERCIA una sola volta la ginestra in un testo " + "riempitivo " * 40,
      spec["id_alfa"], spec["file_alfa"])
# un turno di alfa la cui sessione l'archivio non conosce: lo dice solo il
# percorso del transcript (nello specchio della cartella di alfa)
turno("QUERCIA turno noto solo per percorso PERCORSOSPECCHIO",
      spec["id_ignoto"], spec["file_ignoto"])

# 200 task del predefinito e uno di alfa, stessa cosa per le schede
for i in range(200):
    conn.execute("INSERT INTO tasks(title, status, created_at, updated_at) "
                 "VALUES(?, 'aperto', ?, ?)",
                 ("FAGGIO ginestra ginestra ginestra idea %d" % i, ts, ts))
pid = conn.execute("SELECT id FROM projects WHERE key='quercia'").fetchone()[0]
conn.execute("INSERT INTO tasks(title, project_id, status, created_at, updated_at) "
             "VALUES(?,?, 'aperto', ?, ?)",
             ("QUERCIA unica ginestra tra molte altre parole di riempimento per "
              "abbassare il rango di questa scheda", pid, ts, ts))

# 80 memorie del predefinito e una di alfa
for k in spec["memorie"]:
    conn.execute(
        "INSERT INTO knowledge(name, path, scope, description, type, body, links, "
        "project_id, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (k["nome"], k["path"], k["scope"], k["descrizione"], "feedback", k["corpo"],
         "[]", None, ts))
conn.commit()
store.rebuild_search(conn)
conn.commit()
print(json.dumps({"ok": True}))
"""

ID_IGNOTO = "cccccccc-0000-4000-8000-0000000000aa"


def _prova_guardie(prova, base: Path) -> None:
    """Le guardie che il codice dichiara e nessuna prova esercitava (ognuna e'
    stata vista sopravvivere a una mutazione che la toglie), e i due difetti del
    secondo giro: la ricerca nell'indice FTS che filtra DOPO il taglio per rango
    (chi ha poche cose in un archivio grande non trova niente) e la risposta a
    voce che portava in contesto la ricerca non filtrata."""
    fix = _prepara(base / "guardie")
    if not fix["fixture_ok"]:
        prova("guardie: l'archivio finto si costruisce", False, fix["fixture_err"])
        return
    env, w, claude, ids, dirs = fix["env"], fix["w"], fix["claude"], fix["ids"], fix["dirs"]
    dati = Path(env["PLANCIA_HOME"])
    _scrivi_config(env, comp=_config_comp(w))

    # ---- la cache del riepilogo, scritta da chi chiama l'MCP, torna sotto il nome
    # del compartimento (`viste.chiudi`): due chiamate e la chiave `@alfa` c'e'
    _mcp(fix, "alfa", [("plancia", {"azione": "recap"})])
    con = _apri(env)
    chiavi = {r[0] for r in con.execute("SELECT key FROM meta")}
    con.close()
    prova("MCP: la cache del riepilogo di una sessione di alfa resta sotto `recap_*@alfa` "
          "dopo la prima chiamata (e non nella cache non separata)",
          any(k.startswith("recap_") and k.endswith("@alfa") for k in chiavi)
          and "recap_testo" not in chiavi, str(sorted(chiavi))[:300])

    # ---- il compartimento della sessione MCP si stabilisce anche dal transcript:
    # id sconosciuto ad alfa, cwd di partenza fuori da alfa, transcript nello specchio
    tr = claude / "projects" / _codifica(dirs["alfa"]) / (ID_IGNOTO + ".jsonl")
    tr.write_text("", "utf-8")
    m = _mcp(fix, "alfa", [("plancia_projects", {})], cwd=dirs["predefinito"], sid=ID_IGNOTO)
    prova("MCP: una sessione con id sconosciuto, cwd fuori da alfa e transcript sotto la "
          "codifica di alfa e' trattata da alfa (vede QUERCIA, non FAGGIO)",
          not m[0][0] and "QUERCIA" in m[0][1] and "FAGGIO" not in m[0][1], str(m)[:300])
    m = _mcp(fix, "predefinito", [("plancia_projects", {})], cwd=dirs["predefinito"],
             sid="dddddddd-0000-4000-8000-0000000000dd")
    prova("MCP: una sessione senza nessun segnale di un nominato e' del predefinito",
          not m[0][0] and "FAGGIO" in m[0][1] and "QUERCIA" not in m[0][1], str(m)[:300])

    # ---- l'hook, se il pacchetto non si carica, tace (niente lettura senza filtro)
    scr = base / "hook-rotto"
    (scr / "bin").mkdir(parents=True)
    (scr / "plancia").mkdir()
    shutil.copy(str(RADICE / "bin" / "plancia-hook"), str(scr / "bin" / "plancia-hook"))
    (scr / "plancia" / "__init__.py").write_text("raise ImportError('rotto apposta')\n", "utf-8")
    for nome in ("briefing.md", "briefing.predefinito.md", "briefing.alfa.md"):
        (dati / nome).write_text("BRIEFING DI PROVA FAGGIO QUERCIA\n", "utf-8")
    payload = {"hook_event_name": "SessionStart", "session_id": ids["predefinito"],
               "transcript_path": fix["file"]["predefinito"], "cwd": str(dirs["predefinito"]),
               "source": "startup"}
    p = subprocess.run([PYTHON, str(scr / "bin" / "plancia-hook")], input=json.dumps(payload),
                       capture_output=True, text=True, env=_env_sub(env), timeout=60)
    prova("hook: con dei compartimenti attivi e il pacchetto che non si carica non stampa "
          "niente (nemmeno il briefing non separato)",
          p.returncode == 0 and p.stdout.strip() == "", p.stdout[:200] + p.stderr[:200])
    for nome in ("briefing.md", "briefing.predefinito.md", "briefing.alfa.md"):
        (dati / nome).unlink()

    # ---- il briefing per compartimento che non c'e' ancora lo genera l'hook
    h = _hook(fix, "alfa")
    prova("hook: appena scritta la config, senza un briefing per compartimento, ne genera "
          "uno (la sessione di alfa vede il proprio lavoro e non quello degli altri)",
          "QUERCIA" in h["testo"] and "FAGGIO" not in h["testo"] and "SALICE" not in h["testo"],
          h["testo"][:300] + h["err"][:200])
    prova("hook: il briefing generato al volo lascia anche quello degli altri compartimenti",
          (dati / "briefing.predefinito.md").exists() and (dati / "briefing.beta.md").exists())

    # ---- i briefing dei compartimenti spenti spariscono, gli altri file no
    estraneo = dati / "briefing.v1.2.md"
    estraneo.write_text("un file di chi usa la cartella\n", "utf-8")
    _scrivi_config(env, comp={"beta": {"cartelle": [str(w / "beta")]}, "predefinito": {}})
    subprocess.run([PYTHON, str(RADICE / "bin" / "plancia"), "briefing"],
                   env=_env_sub(env), capture_output=True, timeout=120)
    prova("briefing: togliendo alfa dalla config il suo `briefing.alfa.md` sparisce, quello "
          "di beta resta",
          not (dati / "briefing.alfa.md").exists() and (dati / "briefing.beta.md").exists(),
          str(sorted(f.name for f in dati.glob("briefing*"))))
    prova("briefing: un file con un nome che Plancia non sa scrivere non si tocca",
          estraneo.exists())
    _scrivi_config(env, comp=_config_comp(w))

    # ---- chi non ha mai usato i compartimenti non perde un suo file
    senza = base / "senza-comp"
    env2 = _ambiente(senza)
    _scrivi_config(env2)
    suo = Path(env2["PLANCIA_HOME"]) / "briefing.mio.md"
    suo.write_text("mio\n", "utf-8")
    subprocess.run([PYTHON, str(RADICE / "bin" / "plancia"), "briefing"],
                   env=_env_sub(env2), capture_output=True, timeout=120)
    prova("briefing: senza compartimenti (mai usati) un file `briefing.<nome>.md` di chi usa "
          "la cartella resta dov'e'", suo.exists())
    _scrivi_config(env2, comp={"predefinito": {}})
    subprocess.run([PYTHON, str(RADICE / "bin" / "plancia"), "briefing"],
                   env=_env_sub(env2), capture_output=True, timeout=120)
    prova("config con la sola voce `predefinito`: nessuna copia di config in piu' nella "
          "cartella dei dati",
          not (Path(env2["PLANCIA_HOME"]) / "compartimenti.e1-ultima-valida.json").exists()
          and suo.exists())

    # ---- plancia_task_update con project="" svuota il progetto anche con i compartimenti
    z = _mcp(fix, "alfa", [("plancia_task_add", {"title": "task da svuotare QUERCIA",
                                                 "project": "quercia"})])
    try:
        tid = json.loads(z[0][1])["id"]
    except Exception:  # noqa: BLE001
        tid = None
    if tid is not None:
        u = _mcp(fix, "alfa", [("plancia_task_update", {"id": tid, "project": ""})])
        con = _apri(env)
        pid_dopo = con.execute("SELECT project_id FROM tasks WHERE id=?", (tid,)).fetchone()
        con.close()
        prova("MCP alfa: plancia_task_update con project vuoto svuota il progetto del task",
              not u[0][0] and pid_dopo is not None and pid_dopo[0] is None, str((u, pid_dopo)))
    else:
        prova("MCP alfa: task_add per la prova di project vuoto", False, str(z)[:200])

    # ---- gli indici FTS: chi ha una cosa sola in un archivio grande la trova
    memorie = []
    for i in range(80):
        memorie.append(_memoria("ibisco-cumino-%d" % i, "ibisco cumino", "FAGGIO",
                                w / "pred", claude))
    memorie.append(_memoria("quercia-ibisco-cumino-rara", "ibisco cumino", "QUERCIA",
                            w / "alfa", claude))
    ignoto = claude / "projects" / _codifica(dirs["alfa"]) / (ID_IGNOTO + ".jsonl")
    spec = {"id_pred": ids["predefinito"], "file_pred": fix["file"]["predefinito"],
            "id_alfa": ids["alfa"], "file_alfa": fix["file"]["alfa"],
            "id_ignoto": ID_IGNOTO, "file_ignoto": str(ignoto), "memorie": memorie}
    r = subprocess.run([PYTHON, "-c", _SCRIPT_INDICI.replace("__RADICE__", str(RADICE))],
                       env=dict(_env_sub(env), FIX=json.dumps(spec)),
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        prova("guardie: gli indici grandi si costruiscono", False, (r.stderr or r.stdout)[-600:])
        return
    a = _mcp(fix, "alfa", [("plancia_search", {"query": "ginestra"}),
                           ("plancia_search", {"query": "PERCORSOSPECCHIO"})])
    prova("MCP alfa: un turno solo in un indice di 700 turni degli altri si trova "
          "(il filtro sta dentro la query, non dopo il taglio per rango)",
          "QUERCIA una sola volta" in a[0][1] and "FAGGIO" not in a[0][1], a[0][1][:300])
    prova("MCP alfa: una scheda sola fra 200 degli altri si trova",
          "QUERCIA unica ginestra" in a[0][1], a[0][1][:300])
    prova("MCP alfa: un turno di una sessione sconosciuta, il cui transcript sta nello "
          "specchio di alfa, e' di alfa (il percorso conta)",
          "PERCORSOSPECCHIO" in a[1][1] and "FAGGIO" not in a[1][1], a[1][1][:300])
    b = _mcp(fix, "predefinito", [("plancia_search", {"query": "PERCORSOSPECCHIO"}),
                                  ("plancia_search", {"query": "ginestra"})])
    prova("MCP predefinito: il turno noto per percorso di alfa non si vede",
          "PERCORSOSPECCHIO" not in b[0][1], b[0][1][:300])
    prova("MCP predefinito: la ricerca in un indice grande non porta niente di alfa",
          "QUERCIA" not in b[1][1] and "FAGGIO" in b[1][1], b[1][1][:300])
    r_alfa = _richiamo(fix, "alfa", "ibisco cumino")
    r_pred = _richiamo(fix, "predefinito", "ibisco cumino")
    prova("richiamo alfa: una memoria sola fra 80 del predefinito che rispondono meglio "
          "si trova (il filtro sta dentro la query, prima del LIMIT)",
          "QUERCIA" in r_alfa and "FAGGIO" not in r_alfa, r_alfa[:300])
    prova("richiamo predefinito: le 80 memorie del predefinito, e niente di alfa",
          "FAGGIO" in r_pred and "QUERCIA" not in r_pred, r_pred[:300])

    # ---- dashboard: la stessa ricerca, e lo stato della sessione viva
    srv = _Server(fix)
    try:
        c, corpo = srv.get("/api/search?q=ginestra&compartimento=alfa", testo=True)
        prova("dashboard alfa: la ricerca trova il turno e la scheda di alfa fra le "
              "migliaia degli altri", "QUERCIA una sola volta" in corpo
              and "QUERCIA unica ginestra" in corpo and "FAGGIO" not in corpo, corpo[:300])
        c, corpo = srv.get("/api/search?q=PERCORSOSPECCHIO&compartimento=alfa", testo=True)
        c2, corpo2 = srv.get("/api/search?q=PERCORSOSPECCHIO", testo=True)
        prova("dashboard: il turno noto per percorso e' visibile ad alfa e invisibile al "
              "predefinito", "PERCORSOSPECCHIO" in corpo and "PERCORSOSPECCHIO" not in corpo2,
              corpo[:200] + " | " + corpo2[:200])
        con = _apri(env)
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('live_session', ?)",
                    (ids["alfa"],))
        con.commit()
        con.close()
        _, sa = srv.get("/api/status?compartimento=alfa")
        _, sp = srv.get("/api/status")
        _, sb = srv.get("/api/status?compartimento=beta")
        prova("dashboard: la sessione viva di alfa si vede in alfa e non nelle altre viste "
              "(il pallino 'live' non sparisce con i compartimenti attivi)",
              sa.get("sessione_viva") == ids["alfa"] and not sp.get("sessione_viva")
              and not sb.get("sessione_viva"), str((sa, sp, sb))[:300])

        # ---- la risposta a voce: la ricerca nell'archivio e' quella del compartimento
        segnale = base / "guardie" / "claude-chiamato"
        for comp in ("predefinito", "alfa", "beta"):
            if segnale.exists():
                segnale.unlink()
            sel = "" if comp == "predefinito" else "?compartimento=%s" % comp
            c, d = srv.scrivi("POST", "/api/voice/ask" + sel,
                              {"domanda": "task", "voce": False, "lang": "it"})
            passato = segnale.read_text("utf-8") if segnale.exists() else ""
            pezzo = ""
            if "Risultati di ricerca sull'archivio dell'utente:" in passato:
                pezzo = passato.split("Risultati di ricerca sull'archivio dell'utente:", 1)[1]
                pezzo = pezzo.split("Dati di oggi:", 1)[0]
            altri_ = [x for x in MARCHI if x != comp]
            prova("voce %s: la domanda arriva al modello (con il contesto)" % comp,
                  c == 200 and "Dati di oggi:" in passato, "%s %s" % (c, passato[:200]))
            prova("voce %s: i risultati di ricerca allegati non portano niente degli altri "
                  "compartimenti (ne' il prompt intero)" % comp,
                  _senza(passato, altri_),
                  passato[:400])
            prova("voce %s: i risultati di ricerca allegati ci sono e sono del compartimento"
                  % comp, MARCHI[comp] in pezzo, pezzo[:200])
    finally:
        srv.chiudi()


#: Quanti controlli fa `_prova_voce_intera` (il conteggio dei saltati su Windows).
_CONTROLLI_VOCE_INTERA = 4


def _prova_voce_intera(prova, srv, segnale: Path, etichetta: str, da_stdin: bool) -> None:
    """Una domanda a voce alla dashboard, e il prompt che il `claude` finto ha ricevuto: tutto,
    dalla prima riga (le istruzioni) all'ultima (`Domanda: ...`), con il contesto in mezzo.
    Con un argomento tagliato alla prima riga a capo mancherebbe tutto tranne le istruzioni.
    `da_stdin`: il prompt deve essere arrivato nello stdin (il finto lo segna con `[stdin]`)
    e non nella riga di comando."""
    if segnale.exists():
        segnale.unlink()
    c, d = srv.scrivi("POST", "/api/voice/ask", {"domanda": "task", "voce": False, "lang": "it"})
    passato = segnale.read_text("utf-8") if segnale.exists() else ""
    if segnale.exists():
        segnale.unlink()      # i controlli che contano i lanci di `claude` partono da zero
    cerca = "Risultati di ricerca sull'archivio dell'utente:"
    pezzo = passato.split(cerca, 1)[1].split("Dati di oggi:", 1)[0] if cerca in passato else ""
    prova("%s: la domanda arriva al modello (con il contesto)" % etichetta,
          c == 200 and "Dati di oggi:" in passato, "%s %s" % (c, passato[:200]))
    prova("%s: il prompt arriva intero, fino all'ultima riga (non tagliato alla prima riga a capo)"
          % etichetta,
          "Dati di oggi:" in passato and "Domanda: task" in passato
          and passato.index("Dati di oggi:") < passato.index("Domanda: task"),
          passato[-200:])
    prova("%s: i risultati di ricerca sull'archivio ci sono, di tutti i progetti" % etichetta,
          cerca in passato and any(m in pezzo for m in MARCHI.values()), pezzo[:200])
    argv = passato.split(" [stdin] ", 1)[0]
    if da_stdin:
        prova("%s: il prompt e' nello stdin, non un argomento (la riga di comando finisce con "
              "`--model <m>`)" % etichetta,
              " [stdin] " in passato and argv.split()[-2:-1] == ["--model"], argv[:200])
    else:
        prova("%s: il prompt e' un argomento di `claude -p`, come sempre (niente stdin)" % etichetta,
              bool(passato) and " [stdin] " not in passato and "Sei l'assistente" in argv, argv[:200])


def _apri(env):
    import sqlite3
    con = sqlite3.connect(os.path.join(env["PLANCIA_HOME"], "plancia.db"))
    return con


_SCRIPT_GRANDE = r'''
import json, os, sys, time, random
sys.path.insert(0, "__RADICE__")
from plancia import store
spec = json.loads(os.environ["FIX"])
conn = store.connect(); store.init_db(conn)
ts = "2026-09-20T09:00:00Z"
random.seed(3)
liberi = spec["liberi"]
nom = spec["nominati"]
for i in range(220):
    d = random.choice([liberi, nom])
    pid = store.upsert_project(conn, "p%d" % i, "progetto %d" % i, auto=0, last_activity=ts)
    store.link_project(conn, pid, "path", "%s/pr%d" % (d, i))
conn.commit()
for i in range(3000):
    d = random.choice([liberi, nom])
    conn.execute(
        "INSERT INTO sessions(session_id, project_id, file, cwd, title, first_prompt, started_at, "
        "n_user, agent) VALUES(?,?,?,?,?,?,?,?, 'claude')",
        ("s%d" % i, 1 + i % 220, "/nessun/file/s%d.jsonl" % i, "%s/pr%d" % (d, i % 220),
         "sessione %d" % i, "prompt", ts, 2))
for i in range(900):
    conn.execute("INSERT INTO tasks(title, project_id, session_id, cwd, status, created_at, updated_at) "
                 "VALUES(?,?,?,?, 'aperto', ?, ?)", ("task %d" % i, 1 + i % 220, "s%d" % (i * 3), "", ts, ts))
for i in range(9000):
    conn.execute("INSERT INTO events(ts, kind, title, project_id, ref, dedup) VALUES(?,?,?,?,?,?)",
                 (ts, "sessione", "evento %d" % i, 1 + i % 220, "s%d" % (i % 3000), "e%d" % i))
for i in range(400):
    conn.execute("INSERT INTO knowledge(name, path, scope, description, type, body, links, updated_at) "
                 "VALUES(?,?,?,?,?,?,?,?)", ("m%d" % i, "%s/m%d.md" % (liberi, i), "x", "d", "feedback", "b", "[]", ts))
conn.commit()
from plancia import compartimenti_viste as viste
amb = viste.attivo()
t0 = time.time()
ap = viste.Appartenenze(conn, amb)
t1 = time.time()
o = viste.applica(conn, amb, "alfa", appart=ap)
t2 = time.time()
n = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
print(json.dumps({"calcolo_ms": round((t1 - t0) * 1000), "viste_ms": round((t2 - t1) * 1000),
                  "visibili": n}))
'''


def _prova_archivio_grande(prova, base: Path) -> None:
    """Il filtro su un archivio di dimensioni vere (220 progetti, 3000 sessioni,
    900 task, 9000 eventi, 400 memorie): quanto costa calcolare l'appartenenza e
    montare le viste. Il tempo si riporta nel nome della prova."""
    grande = base / "grande"
    env = _ambiente(grande)
    liberi = os.path.realpath(grande / "w" / "libero")
    nominato = os.path.realpath(grande / "w" / "alfa")
    os.makedirs(liberi, exist_ok=True)
    os.makedirs(nominato, exist_ok=True)
    _scrivi_config(env, comp={"alfa": {"cartelle": [nominato]}, "predefinito": {}})
    r = subprocess.run([PYTHON, "-c", _SCRIPT_GRANDE.replace("__RADICE__", str(RADICE))],
                       env=dict(_env_sub(env), FIX=json.dumps({"liberi": liberi, "nominati": nominato})),
                       capture_output=True, text=True, timeout=300)
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        prova("il filtro su un archivio grande gira", False, (r.stderr or r.stdout)[-600:])
        return
    prova("il filtro su un archivio grande (3000 sessioni, 9000 eventi) costa %d ms di calcolo e "
          "%d ms di viste, sotto i 3 secondi" % (d["calcolo_ms"], d["viste_ms"]),
          d["calcolo_ms"] + d["viste_ms"] < 3000, str(d))
    prova("il filtro su un archivio grande toglie davvero le sessioni dei nominati",
          0 < d["visibili"] < 3000, str(d))


# --------------------------------------------------------------------------
# terzo giro: il comando `plancia` da terminale, i lanci, il registro lungo
# --------------------------------------------------------------------------

def _cli(fix, args, comp=None, sid=None, cwd=None, umano=False, extra=None):
    """Lancia `bin/plancia <args>` come lo lancerebbe chi lo usa: dalla shell di
    una sessione di `comp` (`CLAUDE_CODE_SESSION_ID` e cwd dentro il suo
    compartimento) oppure, con `umano`, da un terminale senza id di sessione.
    Torna `(codice, stdout, stderr)`."""
    env = dict(_env_sub(fix["env"]))
    if sid or (comp and not umano):
        env["CLAUDE_CODE_SESSION_ID"] = sid or fix["ids"][comp]
    if extra:
        env.update(extra)
    run_cwd = str(cwd or (fix["dirs"][comp] if comp else fix["w"]))
    p = subprocess.run([PYTHON, str(RADICE / "bin" / "plancia")] + list(args),
                       capture_output=True, text=True, env=env, cwd=run_cwd, timeout=180)
    return p.returncode, p.stdout, p.stderr


def _cli_pty(fix, args, comp=None, risposte=(), timeout=120):
    """Come `_cli`, ma a un TERMINALE VERO (uno pseudo-terminale): il comando trova
    `isatty()` vero e chiede la conferma; `risposte` sono le righe che una persona
    scriverebbe, una alla volta, quando il comando ha finito di stampare. Torna
    `(codice, tutto quello che e' stato stampato)`. Solo macOS e Linux."""
    import pty
    import select
    env = dict(_env_sub(fix["env"]))
    if comp:
        env["CLAUDE_CODE_SESSION_ID"] = fix["ids"][comp]
    run_cwd = str(fix["dirs"][comp] if comp else fix["w"])
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.chdir(run_cwd)
            os.execve(PYTHON, [PYTHON, str(RADICE / "bin" / "plancia")] + list(args), env)
        finally:
            os._exit(127)
    uscita = b""
    da_dare = list(risposte)
    fine = time.time() + timeout
    codice = None
    try:
        while time.time() < fine:
            pronti, _, _ = select.select([fd], [], [], 0.3)
            if pronti:
                try:
                    pezzo = os.read(fd, 4096)
                except OSError:
                    pezzo = b""
                if not pezzo:
                    break
                uscita += pezzo
                # il comando ha fatto la sua domanda (finisce con "[s/N] " o "[y/N] ")
                if da_dare and (uscita.endswith(b"[s/N] ") or uscita.endswith(b"[y/N] ")):
                    os.write(fd, da_dare.pop(0).encode("utf-8"))
        _, stato = os.waitpid(pid, 0)
        codice = os.waitstatus_to_exitcode(stato) if hasattr(os, "waitstatus_to_exitcode") else stato
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    return codice, uscita.decode("utf-8", "replace")


_SCRIPT_REGISTRO = r'''
import json, os, secrets, sys
sys.path.insert(0, "__RADICE__")
from plancia import config, store
conn = store.connect(); store.init_db(conn)
pid = conn.execute("SELECT id FROM projects WHERE key='faggio'").fetchone()[0]
righe = []
# il registro e' lungo: mille e cinquecento eventi del predefinito, con dati
# abbastanza grossi da spingere gli eventi di alfa fuori dalla coda che si legge
# per prima (256 KB)
for i in range(1500):
    righe.append({"schema": "plancia.evento/1", "id": secrets.token_hex(8),
                  "ts": "2026-09-21T10:%02d:%02dZ" % (i // 60 % 60, i % 60),
                  "tipo": "task.creato", "titolo": "FAGGIO evento %d" % i,
                  "progetto": "faggio", "origine": "prova",
                  "dati": {"nota": "x" * 250}})
# un cambio di padre: il figlio e' di alfa, il padre e' del predefinito
righe.append({"schema": "plancia.evento/1", "id": secrets.token_hex(8),
              "ts": "2026-09-21T11:00:00Z", "tipo": "padre:lotto1",
              "titolo": "QUERCIA progetto sotto FAGGIO progetto", "progetto": "quercia",
              "origine": "prova",
              "dati": {"batch": "lotto1", "figlio": "quercia", "prima": None, "dopo": pid}})
# quello che alfa ha scritto per ultimo di tutti: sta in fondo? no, sta PRIMA
# (le righe di alfa vengono dal fixture, in cima al file)
with open(str(config.DATA_DIR / "eventi.jsonl"), "a", encoding="utf-8") as fh:
    for r in righe[:-1]:
        fh.write(json.dumps(r) + "\n")
with open(str(config.DATA_DIR / "eventi.jsonl"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps(righe[-1]) + "\n")
print(json.dumps({"ok": True}))
'''


def _prova_terzo_giro(prova, base: Path) -> None:
    """Il terzo giro di E1-PLANCIA: chi lancia `plancia` da un terminale vede il
    proprio compartimento (come l'MCP), jarvis e la voce usano la stessa vista
    separata, un lancio e' del compartimento da cui parte, il registro eventi
    lungo non nasconde i pochi eventi di un nominato, il nome del padre di un
    altro compartimento non compare, le scritture della dashboard controllano il
    bersaglio, `briefing.md` non separato non si scrive e si riscrive togliendo
    i compartimenti."""
    fix = _prepara(base / "giro3")
    if not fix["fixture_ok"]:
        prova("terzo giro: l'archivio finto si costruisce", False, fix["fixture_err"])
        return
    env, w, ids, dirs = fix["env"], fix["w"], fix["ids"], fix["dirs"]
    dati = Path(env["PLANCIA_HOME"])
    segnale = base / "giro3" / "claude-chiamato"

    def altri(c):
        return [x for x in MARCHI if x != c]

    # ---- senza compartimenti il comando da terminale e' quello di sempre --------
    for cfg in (None, {"predefinito": {}}):
        _scrivi_config(env, comp=cfg)
        for comp in ("alfa", "predefinito"):
            code, out, err = _cli(fix, ["lavagna"], comp=comp)
            code2, out2, err2 = _cli(fix, ["projects"], comp=comp)
            prova("CLI senza compartimenti%s: una sessione di %s vede tutto (lavagna e progetti)"
                  % (" (la sola voce predefinito)" if cfg else "", comp),
                  code == 0 and code2 == 0 and all(m in out for m in MARCHI.values())
                  and all(m in out2 for m in MARCHI.values()), (out + out2)[:300] + err[:200])
        code, out, err = _cli(fix, ["task", "add", "senza compartimenti SENZACOMP",
                                    "--project", "salice"], comp="alfa")
        prova("CLI senza compartimenti: una scrittura da una sessione di alfa sul progetto di "
              "beta passa come sempre", code == 0 and "SENZACOMP" in out, (out + err)[:300])
    _scrivi_config(env, comp=_config_comp(w))

    # ---- il comando `plancia` da terminale, nei due sensi --------------------
    letture = [
        ("lavagna", ["lavagna"], None),
        ("lanci", ["lanci"], None),
        ("briefing", ["briefing"], None),
        ("sessioni", ["sessioni"], None),
        ("projects", ["projects"], None),
        ("task", ["task", "list", "--status", "tutti"], None),
        ("cerca", ["cerca", "ciliegio"], None),
        ("search", ["search", "ciliegio", "--project", "nessuno-qui"], None),
    ]
    for comp in ("alfa", "beta", "predefinito"):
        for nome, args, _ in letture:
            code, out, err = _cli(fix, args, comp=comp)
            prova("CLI %s da una sessione di %s: esce senza errori" % (nome, comp),
                  code == 0, (out + err)[:300])
            prova("CLI %s da una sessione di %s: non contiene niente degli altri "
                  "compartimenti" % (nome, comp), _senza(out + err, altri(comp)),
                  (out + err)[:500])
            if nome not in ("search",):
                prova("CLI %s da una sessione di %s: vede il proprio lavoro" % (nome, comp),
                      MARCHI[comp] in out, out[:400])

    # ricorda: la memoria di un altro compartimento non si richiama da qui
    code, out, err = _cli(fix, ["ricorda", "come si prepara il risotto allo %s" % PAROLA_ALFA_1],
                          comp="predefinito")
    prova("CLI ricorda da una sessione del predefinito: la memoria di alfa non c'e'",
          code == 0 and "quercia" not in (out + err).lower(), (out + err)[:300])
    code, out, err = _cli(fix, ["ricorda", "come si prepara il risotto allo %s" % PAROLA_ALFA_1],
                          comp="alfa")
    prova("CLI ricorda da una sessione di alfa: trova la memoria di alfa",
          code == 0 and "quercia-ricetta" in out, (out + err)[:300])

    # esporta: un file per compartimento, con dentro solo il compartimento
    for comp in ("alfa", "predefinito"):
        code, out, err = _cli(fix, ["esporta"], comp=comp)
        cand = [f for f in dati.glob("memoria*.html")]
        atteso = dati / ("memoria.%s.html" % comp)
        prova("CLI esporta da una sessione di %s: scrive il file del proprio compartimento"
              % comp, code == 0 and atteso.exists(), (out + err)[:300] + str(cand))
        if atteso.exists():
            testo = atteso.read_text("utf-8")
            prova("CLI esporta da una sessione di %s: il file ha il proprio lavoro e niente "
                  "degli altri" % comp,
                  MARCHI[comp].lower() in testo.lower() and _senza(testo, altri(comp)),
                  "manca il marcatore" if MARCHI[comp].lower() not in testo.lower()
                  else "c'e' qualcosa degli altri")

    # flusso: i conteggi sono quelli del compartimento (una sessione per compartimento)
    code, out, err = _cli(fix, ["flusso"], comp="alfa")
    m = re.search(r"sessioni Claude.*?(\d+)\s*$", out, re.M)
    prova("CLI flusso da una sessione di alfa: conta le sole sessioni di alfa",
          code == 0 and m is not None and m.group(1) == "1", out[:400] + err[:200])

    # eventi (il registro): vedi sotto, dopo aver riempito il registro

    # un terminale umano: senza id di sessione, fuori da ogni nominato e' il
    # predefinito, dentro la cartella di un nominato e' quel nominato
    code, out, err = _cli(fix, ["lavagna"], umano=True, cwd=w)
    prova("CLI: un terminale umano senza id di sessione e fuori da ogni nominato vede il "
          "predefinito (e niente dei nominati)",
          code == 0 and "FAGGIO" in out and _senza(out, ["alfa", "beta"]), out[:300] + err[:200])
    code, out, err = _cli(fix, ["lavagna"], comp="alfa", umano=True)
    prova("CLI: un terminale umano con la cartella corrente dentro alfa vede alfa",
          code == 0 and "QUERCIA" in out and _senza(out, ["beta", "predefinito"]),
          out[:300] + err[:200])
    # una sessione con segnali di due nominati non vede niente
    code, out, err = _cli(fix, ["lavagna"], comp="alfa", sid=ids["beta"])
    prova("CLI: una sessione con segnali di due nominati (id di beta, cartella di alfa) non "
          "vede niente e il comando esce con un errore",
          code != 0 and "compartimenti" in err and "QUERCIA" not in out + err
          and "SALICE" not in out + err, (out + err)[:300])
    code, out, err = _cli(fix, ["ask", "task"], comp="alfa", sid=ids["beta"])
    prova("CLI: la voce (ask) di una sessione incerta non risponde", code != 0, (out + err)[:200])

    # ask, recap, jarvis: il prompt al modello e' del compartimento
    for comp in ("alfa", "beta", "predefinito"):
        if segnale.exists():
            segnale.unlink()
        code, out, err = _cli(fix, ["ask", "task"], comp=comp)
        passato = segnale.read_text("utf-8") if segnale.exists() else ""
        prova("CLI ask da una sessione di %s: il prompt al modello ha il proprio lavoro e "
              "niente degli altri compartimenti" % comp,
              "Dati di oggi:" in passato and MARCHI[comp] in passato
              and _senza(passato, altri(comp)), passato[:500] + err[:200])
    code, out, err = _cli(fix, ["recap", "--day", "2026-09-20"], comp="alfa")
    prova("CLI recap da una sessione di alfa: il riepilogo non nomina gli altri",
          code == 0 and _senza(out + err, altri("alfa")), (out + err)[:400])
    code, out, err = _cli(fix, ["recap", "--day", "2026-09-20"], comp="predefinito")
    prova("CLI recap da una sessione del predefinito: il riepilogo non nomina i nominati",
          code == 0 and _senza(out + err, ["alfa", "beta"]), (out + err)[:400])

    # jarvis: da un nominato la risposta libera non passa dal processo caldo con
    # i tool di Plancia (vedrebbe il predefinito): il prompt ha i soli dati del compartimento
    if segnale.exists():
        segnale.unlink()
    code, out, err = _cli(fix, ["jarvis", "parlami di cose varie che non c'entrano niente"],
                          comp="alfa")
    passato = segnale.read_text("utf-8") if segnale.exists() else ""
    prova("CLI jarvis da una sessione di alfa: la risposta libera si costruisce con i dati "
          "del compartimento nel prompt, senza tool e senza processo caldo",
          "Dati di oggi:" in passato and _senza(passato, altri("alfa"))
          and "stream-json" not in passato and "--allowedTools" not in passato
          and "--disallowedTools" in passato,
          passato[:500] + err[:200])
    # 22-SERVER: niente parte da una frase. Senza un terminale vero (qui una pipe) la
    # scheda si mostra e non si conferma; con un terminale vero (uno pseudo-terminale)
    # chi e' davanti risponde "s" e il task nasce, nel compartimento della sessione.
    code, out, err = _cli(fix, ["jarvis", "aggiungi un task provare JARVISALFA"], comp="alfa")
    con = _apri(env)
    riga = con.execute("SELECT compartimento FROM tasks WHERE title LIKE '%JARVISALFA%'"
                       ).fetchone()
    con.close()
    prova("CLI jarvis da una sessione di alfa, senza terminale: la scheda si mostra e il task NON nasce",
          code == 0 and riga is None and "JARVISALFA" in out and "non eseguito" in out,
          (out + err)[:300] + str(riga))
    code, out = _cli_pty(fix, ["jarvis", "aggiungi un task provare JARVISALFA"], comp="alfa",
                         risposte=["s\n"])
    con = _apri(env)
    riga = con.execute("SELECT compartimento FROM tasks WHERE title LIKE '%JARVISALFA%'"
                       ).fetchone()
    con.close()
    prova("CLI jarvis da una sessione di alfa, a un terminale vero, confermando: il task che crea e' di alfa",
          code == 0 and riga is not None and riga[0] == "alfa", out[-300:] + str(riga))
    code, out, err = _cli(fix, ["task", "list", "--status", "tutti"], comp="predefinito")
    prova("CLI: quel task non compare al predefinito", "JARVISALFA" not in out, out[:300])
    code, out, err = _cli(fix, ["task", "list", "--status", "tutti"], comp="alfa")
    prova("CLI: quel task compare ad alfa (jarvis lo scrive in minuscolo)",
          "jarvisalfa" in out.lower(), out[:300])

    # ---- le scritture da terminale: solo sul proprio compartimento -----------
    con = _apri(env)
    t_beta = con.execute("SELECT id FROM tasks WHERE title='task SALICE con progetto'").fetchone()[0]
    t_alfa = con.execute("SELECT id FROM tasks WHERE title='task QUERCIA con progetto'").fetchone()[0]
    con.close()
    code, out, err = _cli(fix, ["task", "add", "intruso SALICEINTRUSO", "--project", "salice"],
                          comp="alfa")
    con = _apri(env)
    n = con.execute("SELECT COUNT(*) FROM tasks WHERE title LIKE '%SALICEINTRUSO%'").fetchone()[0]
    con.close()
    prova("CLI task add da alfa su un progetto di beta e' rifiutato con un messaggio chiaro "
          "e non crea niente", code != 0 and "compartimento" in err and n == 0,
          (out + err)[:300] + str(n))
    code, out, err = _cli(fix, ["task", "done", str(t_beta)], comp="alfa")
    con = _apri(env)
    stato = con.execute("SELECT status FROM tasks WHERE id=?", (t_beta,)).fetchone()[0]
    con.close()
    prova("CLI task done da alfa su un task di beta e' rifiutato e il task non cambia",
          code != 0 and "compartimento" in err and stato != "fatto", (out + err)[:300] + stato)
    code, out, err = _cli(fix, ["task", "add", "mio QUERCIAMIO", "--project", "quercia"],
                          comp="alfa")
    prova("CLI task add da alfa sul proprio progetto passa", code == 0 and "QUERCIAMIO" in out,
          (out + err)[:300])
    code, out, err = _cli(fix, ["manda", "intruso", "--progetto", "salice"], comp="alfa")
    prova("CLI manda da alfa su un progetto di beta e' rifiutato", code != 0
          and "compartimento" in err, (out + err)[:300])
    code, out, err = _cli(fix, ["manda", "senza progetto"], comp="alfa")
    prova("CLI manda da un nominato senza progetto e' rifiutato (partirebbe da una cartella "
          "qualunque)", code != 0 and "progetto" in err, (out + err)[:300])
    code, out, err = _cli(fix, ["riprendi", str(t_beta)], comp="alfa")
    prova("CLI riprendi da alfa su un task di beta e' rifiutato", code != 0
          and "compartimento" in err, (out + err)[:300])
    code, out, err = _cli(fix, ["riprendi", str(t_alfa)], comp="alfa")
    prova("CLI riprendi da alfa sul proprio task passa", code == 0 and "QUERCIA" in out,
          (out + err)[:300])
    for args in (["riprendi", "--backfill", "--secco"], ["riordina", "--applica", "x.json"],
                 ["init", "--no-sync"]):
        code, out, err = _cli(fix, args, comp="alfa")
        prova("CLI %s da una sessione di un nominato e' rifiutato (amministra tutta Plancia)"
              % args[0], code != 0 and "amministrazione" in err, (out + err)[:300])

    # ---- un lancio e' del compartimento da cui parte -------------------------
    # un progetto di alfa senza cartella: il lancio parte dalla HOME, che non dice
    # di chi e'. E' il caso del tester.
    srv = _Server(fix)
    try:
        c, d = srv.scrivi("POST", "/api/projects?compartimento=alfa",
                          {"name": "progetto senza cartella QUERCIASC", "key": "querciasc"})
        prova("terzo giro: un progetto senza cartella nasce nella vista di alfa", c == 200,
              str((c, d)))
        c, d = srv.scrivi("POST", "/api/cantiere?compartimento=alfa",
                          {"titolo": "lancio QUERCIALANCIO", "progetto": "querciasc"})
        prova("dashboard: il lancio dalla vista di alfa parte", c == 200 and "run" in d,
              str((c, d))[:300])
        run_dash = d.get("run")
        _, in_alfa = srv.get("/api/runs?compartimento=alfa", testo=True)
        _, in_pred = srv.get("/api/runs", testo=True)
        _, in_beta = srv.get("/api/runs?compartimento=beta", testo=True)
        prova("dashboard: il lancio fatto dalla vista di alfa compare in alfa",
              "QUERCIALANCIO" in in_alfa, in_alfa[:300])
        prova("dashboard: e non compare nel predefinito ne' in beta",
              "QUERCIALANCIO" not in in_pred and "QUERCIALANCIO" not in in_beta
              and "querciasc" not in in_pred.lower() and "querciasc" not in in_beta.lower(),
              in_pred[:200])
        c, d = srv.get("/api/runs/%s?compartimento=alfa" % run_dash)
        c2, d2 = srv.get("/api/runs/%s" % run_dash)
        prova("dashboard: il dettaglio del lancio e' di alfa (404 dal predefinito)",
              c == 200 and c2 == 404, str((c, c2)))
        _, ev_pred = srv.get("/api/eventi", testo=True)
        _, ev_alfa = srv.get("/api/eventi?compartimento=alfa", testo=True)
        prova("dashboard: l'evento `lavoro.avviato` del lancio e' di alfa",
              "QUERCIALANCIO" in ev_alfa and "QUERCIALANCIO" not in ev_pred, ev_alfa[:200])
    finally:
        srv.chiudi()
    code, out, err = _cli(fix, ["manda", "lancio da terminale QUERCIACLI", "--progetto",
                                "querciasc"], comp="alfa")
    prova("CLI manda da alfa su un suo progetto senza cartella parte", code == 0
          and "lancio #" in out, (out + err)[:300])
    m = re.search(r"lancio #(\d+)", out)
    id_cli = m.group(1) if m else "?"
    code, out, err = _cli(fix, ["lanci"], comp="alfa")
    code2, out2, err2 = _cli(fix, ["lanci"], comp="predefinito")
    code3, out3, err3 = _cli(fix, ["lanci", id_cli], comp="predefinito")
    prova("CLI: il lancio fatto da alfa compare nei lanci di alfa e non in quelli del "
          "predefinito (ne' come dettaglio)",
          re.search(r"^#%s\s" % id_cli, out, re.M) is not None
          and re.search(r"^#%s\s" % id_cli, out2, re.M) is None
          and "inesistente" in out3, out[:300] + " | " + out2[:300] + " | " + out3[:100])
    m1 = _mcp(fix, "alfa", [("plancia_manda", {"titolo": "lancio da MCP QUERCIAMCP",
                                               "progetto": "querciasc"}),
                            ("plancia_lanci", {})])
    m2 = _mcp(fix, "predefinito", [("plancia_lanci", {})])
    prova("MCP: il lancio fatto da alfa su un suo progetto senza cartella compare ai lanci "
          "di alfa e non a quelli del predefinito",
          not m1[0][0] and "QUERCIAMCP" in m1[1][1] and "QUERCIAMCP" not in m2[0][1]
          and "QUERCIACLI" not in m2[0][1], str((m1, m2))[:400])
    # il lancio di un progetto del predefinito, dalla vista del predefinito, e' suo
    srv = _Server(fix)
    try:
        c, d = srv.scrivi("POST", "/api/cantiere",
                          {"titolo": "lancio FAGGIOLANCIO", "progetto": "faggio"})
    finally:
        srv.chiudi()
    con = _apri(env)
    colonne = {r[1] for r in con.execute("PRAGMA table_info(runs)")}
    riga = con.execute("SELECT %s FROM runs ORDER BY id DESC LIMIT 1"
                       % ("compartimento" if "compartimento" in colonne else "''")).fetchone()
    con.close()
    prova("dashboard: un lancio dalla vista del predefinito non porta un compartimento "
          "nominato, ma quello dalla vista di alfa si', nella colonna dei lanci",
          c == 200 and riga is not None and not riga[0] and "compartimento" in colonne,
          str((c, d, riga, sorted(colonne))))

    # ---- il registro eventi lungo --------------------------------------------
    r = subprocess.run([PYTHON, "-c", _SCRIPT_REGISTRO.replace("__RADICE__", str(RADICE))],
                       env=_env_sub(env), capture_output=True, text=True, timeout=120)
    prova("terzo giro: il registro lungo si costruisce", r.returncode == 0, r.stderr[-400:])
    code, out, err = _cli(fix, ["eventi", "--limite", "20"], comp="alfa")
    prova("CLI eventi da alfa: gli eventi di alfa si trovano anche con 1500 eventi del "
          "predefinito in fondo al registro (il filtro sta prima del taglio)",
          code == 0 and "QUERCIA" in out and "FAGGIO" not in out, out[:500] + err[:200])
    m = _mcp(fix, "alfa", [("plancia_eventi", {"limite": 20})])
    prova("MCP eventi da alfa: idem", not m[0][0] and "QUERCIA" in m[0][1]
          and "FAGGIO" not in m[0][1], m[0][1][:400])
    m = _mcp(fix, "predefinito", [("plancia_eventi", {"limite": 5})])
    prova("MCP eventi dal predefinito: gli ultimi sono i suoi", not m[0][0]
          and "FAGGIO evento" in m[0][1] and "QUERCIA" not in m[0][1], m[0][1][:300])
    m = _mcp(fix, "beta", [("plancia_eventi", {"limite": 20})])
    prova("MCP eventi da beta: i suoi eventi (pochi, in un registro lungo) si trovano",
          not m[0][0] and "SALICE" in m[0][1] and "FAGGIO" not in m[0][1]
          and "QUERCIA" not in m[0][1], m[0][1][:300])
    srv = _Server(fix)
    try:
        c, corpo = srv.get("/api/eventi?compartimento=alfa&limite=20", testo=True)
        prova("dashboard: /api/eventi di alfa trova i suoi eventi in un registro lungo",
              c == 200 and "QUERCIA" in corpo and "FAGGIO" not in corpo, corpo[:400])
        # il nome del padre del predefinito non compare nei titoli degli eventi di alfa
        c, corpo_p = srv.get("/api/eventi?compartimento=alfa&tipo=padre:lotto1", testo=True)
        prova("dashboard: l'evento di cambio di padre e' visibile ad alfa, ma senza il nome "
              "del padre (che e' del predefinito)",
              "cambio di padre" in corpo_p and "FAGGIO" not in corpo_p
              and "faggio" not in corpo_p.lower(), corpo_p[:400])
        m = _mcp(fix, "alfa", [("plancia_eventi", {"tipo": "padre:lotto1"})])
        prova("MCP: l'evento di cambio di padre di alfa non nomina il padre",
              not m[0][0] and "cambio di padre" in m[0][1] and "FAGGIO" not in m[0][1],
              m[0][1][:300])
        code, out, err = _cli(fix, ["eventi", "--tipo", "padre:lotto1"], comp="alfa")
        prova("CLI: idem", code == 0 and "cambio di padre" in out and "FAGGIO" not in out,
              out[:300])
        # ---- le scritture della dashboard controllano il bersaglio -------------
        con = _apri(env)
        p_beta = con.execute("SELECT id FROM posts WHERE text LIKE '%SALICE%'").fetchone()[0]
        con.close()
        casi = [
            ("PATCH", "/api/tasks/%d?compartimento=alfa" % t_beta, {"status": "fatto"}),
            ("PATCH", "/api/tasks/%d" % t_alfa, {"status": "fatto"}),
            ("DELETE", "/api/tasks/%d?compartimento=alfa" % t_beta, {}),
            ("POST", "/api/tasks?compartimento=alfa", {"title": "x SALICEDASH", "project": "salice"}),
            ("PATCH", "/api/tasks/%d?compartimento=alfa" % t_alfa, {"project": "salice"}),
            ("PATCH", "/api/posts/%d?compartimento=alfa" % p_beta, {"status": "pubblicato"}),
            ("POST", "/api/posts?compartimento=alfa", {"text": "post SALICEDASH", "project": "salice"}),
            ("PATCH", "/api/projects/salice?compartimento=alfa", {"summary": "SALICEDASH"}),
            ("POST", "/api/events?compartimento=alfa", {"title": "nota SALICEDASH", "project": "salice"}),
            ("POST", "/api/cantiere?compartimento=alfa", {"titolo": "x", "progetto": "salice"}),
            ("POST", "/api/cantiere?compartimento=alfa", {"titolo": "x", "task_id": t_beta}),
            ("POST", "/api/riprendi/%d?compartimento=alfa" % t_beta, {"background": True}),
        ]
        for metodo, path, corpo_in in casi:
            c, d = srv.scrivi(metodo, path, corpo_in)
            prova("dashboard: %s %s e' rifiutato (il bersaglio e' di un altro compartimento)"
                  % (metodo, path.split("?")[0] + ("" if "compartimento" in path
                                                    else " dalla vista del predefinito")),
                  c == 400 and "compartimento" in json.dumps(d).lower(), str((c, d))[:200])
        con = _apri(env)
        stati = dict(con.execute("SELECT title, status FROM tasks WHERE id IN (?, ?)",
                                 (t_beta, t_alfa)).fetchall())
        n = con.execute("SELECT COUNT(*) FROM tasks WHERE title LIKE '%SALICEDASH%'").fetchone()[0]
        n2 = con.execute("SELECT COUNT(*) FROM posts WHERE text LIKE '%SALICEDASH%'").fetchone()[0]
        s_beta = con.execute("SELECT summary FROM projects WHERE key='salice'").fetchone()[0]
        n3 = con.execute("SELECT COUNT(*) FROM events WHERE title LIKE '%SALICEDASH%'").fetchone()[0]
        n4 = con.execute("SELECT COUNT(*) FROM runs WHERE prompt LIKE '%SALICE%' AND stato != 'fallito'"
                         ).fetchone()[0]
        con.close()
        prova("dashboard: dopo i tentativi incrociati nessun bersaglio e' cambiato",
              "fatto" not in stati.values() and n == 0 and n2 == 0 and "SALICEDASH" not in s_beta
              and n3 == 0 and n4 == 0, str((stati, n, n2, s_beta, n3, n4)))
        c, d = srv.scrivi("PATCH", "/api/tasks/%d?compartimento=alfa" % t_alfa,
                          {"priority": 1})
        prova("dashboard: la stessa scrittura sul proprio compartimento passa", c == 200,
              str((c, d))[:200])
        c, d = srv.scrivi("POST", "/api/jarvis?compartimento=alfa",
                          {"testo": "aggiungi un task provare JARVISDASH", "voce": False})
        con = _apri(env)
        riga_prima = con.execute("SELECT compartimento FROM tasks WHERE title LIKE '%JARVISDASH%'"
                                 ).fetchone()
        con.close()
        prova("dashboard: jarvis dalla vista di alfa prepara la scheda e non crea niente",
              c == 200 and riga_prima is None and (d.get("proposta") or {}).get("id"), str((c, d))[:300])
        pid_alfa = (d.get("proposta") or {}).get("id", "x")
        c2, d2 = srv.scrivi("POST", "/api/jarvis/conferma?compartimento=beta", {"id": pid_alfa})
        con = _apri(env)
        riga_beta = con.execute("SELECT compartimento FROM tasks WHERE title LIKE '%JARVISDASH%'"
                                ).fetchone()
        con.close()
        prova("dashboard: la scheda di alfa non si conferma dalla vista di beta",
              c2 == 200 and not d2.get("eseguita") and riga_beta is None, str((c2, d2))[:200])
        c, d = srv.scrivi("POST", "/api/jarvis/conferma?compartimento=alfa", {"id": pid_alfa})
        con = _apri(env)
        riga = con.execute("SELECT compartimento FROM tasks WHERE title LIKE '%JARVISDASH%'"
                           ).fetchone()
        con.close()
        prova("dashboard: confermata dalla vista di alfa, il task nasce ed e' di alfa",
              c == 200 and riga is not None and riga[0] == "alfa", str((c, d, riga))[:300])
        if segnale.exists():
            segnale.unlink()
        c, d = srv.scrivi("POST", "/api/jarvis?compartimento=beta",
                          {"testo": "parlami di cose varie che non c'entrano niente",
                           "voce": False})
        passato = segnale.read_text("utf-8") if segnale.exists() else ""
        prova("dashboard: jarvis dalla vista di beta risponde con i dati di beta nel prompt e "
              "niente degli altri", c == 200 and "Dati di oggi:" in passato
              and _senza(passato, altri("beta")) and "stream-json" not in passato,
              str((c, d))[:200] + passato[:300])
        c, d = srv.scrivi("POST", "/api/jarvis?compartimento=alfa",
                          {"testo": "ripeti", "voce": False})
        prova("dashboard: `ripeti` in alfa ripete l'ultima risposta di alfa e non quella "
              "di un'altra vista", c == 200 and "SALICE" not in json.dumps(d)
              and "FAGGIO" not in json.dumps(d), str((c, d))[:300])
    finally:
        srv.chiudi()

    # ---- `briefing.md` non separato -------------------------------------------
    subprocess.run([PYTHON, str(RADICE / "bin" / "plancia"), "briefing"],
                   env=_env_sub(env), capture_output=True, timeout=120)
    prova("briefing: con i compartimenti attivi `briefing.md` non esiste e ci sono i file "
          "per compartimento",
          not (dati / "briefing.md").exists() and (dati / "briefing.alfa.md").exists()
          and (dati / "briefing.predefinito.md").exists(),
          str(sorted(f.name for f in dati.glob("briefing*"))))
    _scrivi_config(env, comp={"predefinito": {}})
    h = _hook(fix, "predefinito")
    prova("briefing: togliendo i compartimenti la prima sessione riceve subito il briefing "
          "completo (l'hook lo riscrive)",
          "QUERCIA" in h["testo"] and "FAGGIO" in h["testo"] and "SALICE" in h["testo"],
          h["testo"][:300] + h["err"][:200])
    prova("briefing: e `briefing.md` e' tornato, senza i file dei compartimenti spenti",
          (dati / "briefing.md").exists() and not (dati / "briefing.alfa.md").exists(),
          str(sorted(f.name for f in dati.glob("briefing*"))))
    _scrivi_config(env, comp=_config_comp(w))

    # ---- la dashboard sul telefono e il drawer: il sorgente ---------------------
    css = (RADICE / "web" / "style.css").read_text("utf-8")
    app = (RADICE / "web" / "app.js").read_text("utf-8")
    m = re.search(r"@media \(max-width: 500px\) \{(.*?)\n\}", css, re.S)
    prova("front: sotto i 500 px il selettore di compartimento sta accanto alla ricerca e si "
          "stringe (non esce dallo schermo e non ruba una riga)",
          m is not None and "#sel-compartimento" in m.group(1) and "min-width: 0" in m.group(1)
          and "flex: 0 1 auto" in m.group(1), (m.group(1) if m else "nessuna regola")[:200])
    prova("front: il selettore non ha piu' una larghezza minima scritta in linea (batterebbe "
          "la regola del CSS)", "sel.style.minWidth" not in app)
    gestore = app.split("sel.addEventListener('change'", 1)[-1].split("});", 1)[0]
    prova("front: cambiando compartimento il drawer aperto si chiude",
          "$('#drawer').hidden = true" in gestore, gestore[:300])
