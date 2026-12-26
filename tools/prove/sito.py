"""Prove per LOTTO-L4-SITO: sito, versione e workflow di pubblicazione.

Guarda solo file di testo (site/index.html, i tre file di versione,
.github/workflows/pages.yml), niente archivio: non serve una `PLANCIA_HOME`
diversa da quella che `tools/prova.py` fissa già per tutta la suite.

L'em dash nei testi pubblici e il numero di prove dichiarato dal README sono
già controllati da `tools/prova.py` stesso (vedi il blocco "stile" e
"readme"): non li si ripete qui.
"""

import json
import re
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent.parent

IMG_SRC = re.compile(r'<img\s[^>]*\bsrc="([^"]+)"')


def sezione(nome):
    """Il corpo della sezione marcata `<!-- nome -->`, fino al prossimo
    commento di sezione. Le sezioni di LOTTO-L4-SITO usano tutte la stessa
    forma di commento (una riga di trattini e il nome in mezzo)."""
    return re.compile(r"<!--[- ]*" + re.escape(nome) + r"[- ]*-->(.*?)(?=<!--[- ]*\w)", re.S)


def esegui(prova):
    indice = RADICE / "site" / "index.html"
    testo = indice.read_text(encoding="utf-8") if indice.exists() else ""
    prova("site/index.html esiste", bool(testo))
    if not testo:
        return

    # ------------------------------------------------------- immagini citate
    riferite = IMG_SRC.findall(testo)
    prova("il sito cita almeno un'immagine", bool(riferite))
    mancanti = []
    for src in riferite:
        if src.startswith(("http:", "https:", "data:")):
            continue
        if not (RADICE / "site" / src).exists():
            mancanti.append(src)
    prova("ogni <img src> di site/index.html esiste in site/img",
          not mancanti, str(mancanti))

    # Il sito parla come la dashboard: la pagina del giorno in evidenza, poi il resto.
    for nome, immagine, parole in (
            ("apertura", "img/page.webp", ("One page", "Una pagina")),
            ("pagina", "img/answer.webp", ("tap", "tocchi")),
            ("costi", "img/switch.webp", ("No model is called", "Non parte nessun modello")),
            ("resto", "img/mac-task.png", ("that very session", "proprio quella sessione")),
            ("installa", "/plugin install plancia@plancia", ("Install", "Installazione")),
            ("dati", "~/.plancia", ("Read only", "Solo lettura")),
            ("prezzo", "€15", ("Signed build", "Build firmata")),
            ("domande", "<details>", ("Questions", "Domande"))):
        trovata = sezione(nome).search(testo)
        corpo = trovata.group(1) if trovata else ""
        prova("sito: la sezione %s c'e', con il suo contenuto, in inglese e in italiano" % nome,
              immagine in corpo and all(p in corpo for p in parole)
              and 'data-lingua="en"' in corpo and 'data-lingua="it"' in corpo, corpo[:200])
    prova("sito: ogni frase ha le due lingue",
          testo.count('data-lingua="en"') == testo.count('data-lingua="it"') > 40)
    prova("sito: ogni immagine si apre nella galleria, nessuna in un'altra pagina",
          'src="gallery.js"' in testo and 'target="_blank"' not in testo
          and testo.count('<a href="img/') + testo.count('href="img/page-phone') >= 8)
    stile = (RADICE / "site" / "style.css").read_text(encoding="utf-8")
    prova("sito: lo stesso accento e lo stesso fondo della dashboard, chiaro e scuro",
          all(c in stile and c in (RADICE / "web" / "style.css").read_text(encoding="utf-8")
              for c in ("#0a62d9", "#f5f5f7", "#1c1c1e", "#2a2a2d"))
          and "prefers-color-scheme: dark" in stile)
    prova("sito: nessuna richiesta a terzi (font, script, immagini)",
          not re.search(r'(?:src|srcset)="https?:|url\(["\']?https?:|@import', testo + stile))
    prova("il sito non cita piu' le immagini della 1.x (today, board, projects, recap, cerca)",
          not re.search(r"img/(today|board|projects|recap|cerca)\.png", testo))
    prova("l'immagine social (og:image) e' una di quelle che il sito ha davvero",
          'og:image" content="https://nerln.github.io/plancia/img/preview.png"' in testo
          and (RADICE / "site" / "img" / "preview.png").exists())
    dati = re.search(r'<script type="application/ld\+json">(.*?)</script>', testo, re.S)
    dati = json.loads(dati.group(1)) if dati else {}
    descrizione = re.search(r'<meta name="description" content="([^"]*)"', testo).group(1)
    ufficiale = "https://nerln.github.io/plancia/"
    prova("sito: i motori di ricerca trovano un h1 solo, l'indirizzo ufficiale, la mappa e i dati del programma",
          len(re.findall(r"<h1[ >]", testo)) == 1 and "noindex" not in testo
          and f'<link rel="canonical" href="{ufficiale}">' in testo
          and 120 <= len(descrizione) <= 160
          and len(re.search(r"<title>([^<]*)</title>", testo).group(1)) < 60
          and dati.get("url") == ufficiale and dati.get("description") == descrizione
          and f"<loc>{ufficiale}</loc>" in (RADICE / "site" / "sitemap.xml").read_text(encoding="utf-8"),
          descrizione)
    pesanti = [f.name for f in (RADICE / "site" / "img").glob("*.png") if f.stat().st_size > 1_000_000]
    prova("ogni PNG del sito pesa meno di 1 MB", not pesanti, str(pesanti))

    # -------------------------------------------------------------- gergo
    prova("\"20 tool\" non compare nel sito (sono 7 schemi dietro un dispatcher)",
          "20 tool" not in testo and "20 strumenti" not in testo
          and "twenty tools" not in testo.lower())
    prova("\"lavagna\" non compare piu' nel sito (rinominata Tutti i task/All tasks)",
          "lavagna" not in testo.lower())

    # ----------------------------------------------------------- le versioni
    # Niente `tomllib` (Python 3.11+): questo lotto gira su 3.9, quindi la
    # riga `version = "..."` si legge con una regex invece che con un parser
    # TOML vero, che qui sarebbe una dipendenza in più per un file di tre righe.
    versioni = {}
    pyproject = RADICE / "pyproject.toml"
    if pyproject.exists():
        m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"), re.M)
        versioni["pyproject.toml"] = m.group(1) if m else None

    init_py = RADICE / "plancia" / "__init__.py"
    if init_py.exists():
        m = re.search(r'__version__\s*=\s*"([^"]+)"', init_py.read_text(encoding="utf-8"))
        versioni["plancia/__init__.py"] = m.group(1) if m else None

    build_sh = RADICE / "mac" / "build.sh"
    if build_sh.exists():
        m = re.search(r'^VERSIONE="([^"]+)"', build_sh.read_text(encoding="utf-8"), re.M)
        versioni["mac/build.sh"] = m.group(1) if m else None

    prova("le tre versioni si leggono tutte", all(versioni.values()), str(versioni))

    def _tupla(v):
        return tuple(int(x) for x in v.split(".")) if v and re.fullmatch(r"\d+(\.\d+)*", v) else ()

    # La versione attesa non e' scritta qui a mano (si fisserebbe a 1.1.0 e
    # bloccherebbe il primo rilascio successivo, vedi la critica del 26/09):
    # si legge dalla prima voce "## X.Y.Z" di docs/NOVITA.md, che e' la fonte
    # vera del numero corrente (piu'-recente-in-cima).
    novita = RADICE / "docs" / "NOVITA.md"
    attesa = None
    if novita.exists():
        m = re.search(r"(?m)^##\s+(\d+\.\d+\.\d+)\b", novita.read_text(encoding="utf-8"))
        attesa = m.group(1) if m else None
    prova("docs/NOVITA.md dichiara una versione corrente (prima voce '## X.Y.Z')",
          attesa is not None)

    # Il pacchetto Python e il sito non cambiano numero finche' non si rilascia.
    # L'app Mac invece si prepara prima: durante la 2.0 (LOTTO-MAC2) mac/build.sh porta
    # gia' 2.0.0 mentre pyproject e __init__ sono ancora alla 1.x. Tolleranza voluta e
    # stretta: la versione del Mac puo' essere uguale a quella dichiarata, oppure
    # maggiore (una release in preparazione), mai minore. rilascia.sh riallinea le tre
    # al momento del rilascio, e da quel momento la prova torna a esigere l'uguaglianza.
    python_v = {k: v for k, v in versioni.items() if k != "mac/build.sh"}
    prova("pyproject.toml e plancia/__init__.py coincidono",
          len(set(python_v.values())) == 1, str(python_v))
    if attesa:
        prova(f"pyproject.toml e plancia/__init__.py sono la versione dichiarata da NOVITA.md ({attesa})",
              set(python_v.values()) == {attesa}, str(python_v))
        mac_v = versioni.get("mac/build.sh")
        prova(f"mac/build.sh e' la versione dichiarata ({attesa}) oppure una successiva in preparazione",
              mac_v is not None and _tupla(mac_v) >= _tupla(attesa), str(versioni))

    # ------------------------------------------------------------- pages.yml
    pages = RADICE / ".github" / "workflows" / "pages.yml"
    if pages.exists():
        testo_pages = pages.read_text(encoding="utf-8")
        # Solo il blocco `push:` non deve avere `branches` (niente deploy a
        # ogni push su main): un futuro `pull_request: branches: [...]`
        # legittimo altrove nel file non deve far fallire questa prova.
        blocco_push = re.search(r"(?m)^\s*push:\s*\n((?:^\s{4,}.*\n?)*)", testo_pages)
        prova("pages.yml ha un blocco 'push'", blocco_push is not None, testo_pages)
        if blocco_push:
            prova("pages.yml non ha 'branches' sotto push (niente deploy a ogni push su main)",
                  "branches" not in blocco_push.group(1), blocco_push.group(1))
        prova("pages.yml parte su workflow_dispatch",
              "workflow_dispatch" in testo_pages)
        prova("pages.yml parte sui tag v*",
              re.search(r"tags:\s*\[?\s*['\"]v\*", testo_pages) is not None)
    else:
        prova("pages.yml esiste", False)
