"""Avvisi della macchina: swap alto e processi orfani, notificati da Plancia.app.

Li decide il server gia' acceso (`plancia serve`): nessun demone nuovo. Un thread del
server legge lo swap ogni 5 minuti (`sysctl vm.swapusage`, costa niente) e gli orfani
ogni 15 (`faro json`, che fa una sonda sola per lettura). La notifica parte una volta
per episodio, non a ogni lettura:

- swap: l'episodio comincia quando supera la soglia (di serie 2 GB, `avviso_swap_gb`
  in config.json) e finisce quando scende sotto i tre quarti della soglia; senza
  questo margine uno swap che oscilla intorno ai 2 GB notificherebbe ogni 5 minuti;
- orfani: l'episodio comincia quando ce n'e' almeno uno e finisce quando non ce ne
  sono piu'. Il rimedio e' `faro reap` (o "Chiudi gli orfani" nella vista Macchina):
  qui non si chiude niente.

Spenti di serie: li accende `"avvisi_macchina": true` in config.json. Solo su macOS, e
solo mentre Plancia.app e' aperta: un avviso non deve aprire un'app che era chiusa.
"""

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

GB = 1024 ** 3
SOGLIA_SWAP_GB = 2.0
PERIODO_SECONDI = 300
GIRI_PER_ORFANI = 3


def leggi_swap(uscita: str):
    """I byte di swap usati da `sysctl -n vm.swapusage`
    ("total = 6144.00M  used = 5412.75M  free = 731.25M  (encrypted)"), o None."""
    m = re.search(r"used\s*=\s*([\d.]+)([KMGT])", uscita or "")
    if not m:
        return None
    return int(float(m.group(1)) * 1024 ** "KMGT".index(m.group(2)) * 1024)


def swap_usato():
    try:
        from . import piattaforma
        r = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True,
                           text=True, timeout=10, **piattaforma.opzioni_processo(),
                           **piattaforma.opzioni_utf8())
        return leggi_swap(r.stdout)
    except Exception:
        return None


def eseguibile_faro():
    """Dove sta faro: il server gira sotto launchd, senza il PATH della shell."""
    casa = str(Path.home())
    for p in (f"{casa}/.local/bin/faro", "/opt/homebrew/bin/faro", "/usr/local/bin/faro"):
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def orfani():
    """Gli orfani secondo faro (righe di `faro json` nello strato "orfani"), o None
    se faro non c'e' o non risponde."""
    exe = eseguibile_faro()
    if not exe:
        return None
    try:
        from . import piattaforma
        r = subprocess.run([exe, "json"], capture_output=True, text=True, timeout=90,
                           **piattaforma.opzioni_processo(), **piattaforma.opzioni_utf8())
        righe = json.loads(r.stdout).get("righe") or []
    except Exception:
        return None
    return [x for x in righe if isinstance(x, dict) and x.get("strato") == "orfani"]


class Episodi:
    """Quando notificare: una volta all'inizio di ogni episodio."""

    def __init__(self, soglia_swap_gb=SOGLIA_SWAP_GB):
        self.soglia = float(soglia_swap_gb) * GB
        self.rientro = self.soglia * 0.75
        self.swap_alto = False
        self.con_orfani = False

    def swap(self, usati):
        """La notifica (titolo, testo) da mandare per questo valore di swap, o None."""
        if usati is None:
            return None
        if not self.swap_alto and usati > self.soglia:
            self.swap_alto = True
            return ("Plancia: la macchina usa lo swap",
                    f"{usati / GB:.1f} GB di swap in uso: la memoria non basta. "
                    "Chiudi una sessione o un simulatore prima di avviare altro.")
        if self.swap_alto and usati < self.rientro:
            self.swap_alto = False
        return None

    def orfani(self, righe):
        """La notifica per questi orfani, o None (righe None: faro non ha risposto)."""
        if righe is None:
            return None
        if righe and not self.con_orfani:
            self.con_orfani = True
            mb = sum(int(r.get("rss") or 0) for r in righe) / 1024 ** 2
            n = len(righe)
            return ("Plancia: processi orfani",
                    f"{n} {'processo orfano tiene' if n == 1 else 'processi orfani tengono'} "
                    f"{mb:.1f} MB. Chiudili da Plancia, vista Macchina, o con faro reap.")
        if not righe:
            self.con_orfani = False
        return None


def ciclo(notifica, episodi=None, periodo=PERIODO_SECONDI, swap_fn=swap_usato,
          orfani_fn=orfani, giri=None, dormi=time.sleep):
    """Il thread del server. `giri` (solo per le prove) ferma dopo N giri."""
    episodi = episodi or Episodi()
    n = 0
    while giri is None or n < giri:
        try:
            avviso = episodi.swap(swap_fn())
            if avviso:
                notifica(*avviso)
            if n % GIRI_PER_ORFANI == 0:
                avviso = episodi.orfani(orfani_fn())
                if avviso:
                    notifica(*avviso)
        except Exception:
            pass
        n += 1
        if giri is None or n < giri:
            dormi(periodo)


def app_aperta() -> bool:
    from . import piattaforma
    try:
        return subprocess.run(["pgrep", "-x", "Plancia"], capture_output=True,
                              timeout=10, **piattaforma.opzioni_figlio()).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def notifica(titolo, testo, aperta=app_aperta, manda=None) -> bool:
    """Un indirizzo plancia:// aprirebbe l'app: a finestra chiusa non si manda niente."""
    if not aperta():
        return False
    if manda is None:
        from .cli import _notifica_con_app as manda
    return manda(titolo, testo)


def avvia(cfg: dict):
    """Fa partire il thread se e' acceso in config.json, su macOS."""
    from . import piattaforma
    if piattaforma._p(None) != piattaforma.MAC or cfg.get("avvisi_macchina") is not True:
        return False
    soglia = cfg.get("avviso_swap_gb", SOGLIA_SWAP_GB)
    t = threading.Thread(target=ciclo, args=(notifica, Episodi(soglia)), daemon=True)
    t.start()
    return True
